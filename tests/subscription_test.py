"""python tests/subscription_test.py — 30 días extra con tarjeta, contra SQLite en memoria y Mercado Pago simulado."""
import os, sys, types, sqlite3, asyncio, contextlib
from datetime import timedelta
class HTTPException(Exception):
    def __init__(self, status_code, detail=""): self.status_code, self.detail = status_code, detail
class APIRouter:
    def __init__(self, prefix=""): self.r = {}
    def post(self, p):
        def d(f): self.r[p] = f; return f
        return d
fa = types.ModuleType("fastapi"); fa.APIRouter, fa.HTTPException, fa.Request = APIRouter, HTTPException, object
fa.Depends = lambda f=None: None; sys.modules["fastapi"] = fa
pd = types.ModuleType("pydantic"); pd.BaseModel = object; sys.modules["pydantic"] = pd
sys.modules.setdefault("requests", types.ModuleType("requests"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ["APP_BASE_URL"] = "https://ej.com"
import billing as B

con = sqlite3.connect(":memory:"); con.row_factory = sqlite3.Row
con.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,email,created_at,plan DEFAULT 'free',plan_expires_at,trial_ends_at,sub_id,sub_status,sub_next_charge)")
con.execute("CREATE TABLE payments(id INTEGER PRIMARY KEY,user_id,plan,mp_payment_id UNIQUE,status,amount)")
con.execute("INSERT INTO users(id,email,trial_ends_at) VALUES(1,'a@b.com',?)", (B.fmt(B.now() - timedelta(days=1)),))
class DB:
    @contextlib.contextmanager
    def conn(self): yield con; con.commit()
mp = {}
class Res:
    def __init__(self, j): self.status_code, self._j = 200, j
    def json(self): return self._j
def fake(method, path, **kw):
    if method == "POST":
        mp["pre"] = dict(kw["json"], id="abc123", init_point="https://mp/x")
    elif method == "PUT": mp["pre"]["status"] = kw["json"]["status"]
    elif path.startswith("/authorized_payments"):
        return Res({"preapproval_id": "abc123", "transaction_amount": 9900, "payment": {"id": 77, "status": "approved"}})
    return Res(mp["pre"])
B._mp = fake
R = B.make_router(None, lambda uid: None, DB()).r
row = lambda: con.execute("SELECT * FROM users").fetchone()
user = lambda: {"id": 1, "email": "a@b.com", "billing": B.access(row())}
class Req:
    query_params, headers = {}, {}
    def __init__(self, b): self.b = b
    async def json(self): return self.b
hook = lambda kind, i: asyncio.run(R["/webhook"](Req({"type": kind, "data": {"id": i}})))

assert user()["billing"]["offer"]
assert R["/subscribe"](Req(None), user())["init_point"]
assert user()["billing"]["state"] == "free" and user()["billing"]["offer"]     # sin tarjeta no hay días
mp["pre"]["status"] = "authorized"; R["/subscription/sync"](user())
b = user()["billing"]; assert b["state"] == "paid" and b["days_left"] in (31, 32) and not b["offer"], b
hook("subscription_authorized_payment", "999"); hook("subscription_authorized_payment", "999")
assert con.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1           # no se acredita dos veces
R["/subscription/cancel"](user())
b = user()["billing"]; assert b["subscription"]["status"] == "cancelled" and not b["offer"], b
print("subscription: OK")
