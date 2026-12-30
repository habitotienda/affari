"""Registro sin datos del negocio, cupos de catálogos por plan, productos por catálogo y migración de cuentas viejas."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ["DATABASE_URL"] = ""
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
import database as db
db.DB_PATH = os.environ["DB_PATH"]
import app as A
from fastapi.testclient import TestClient

c = TestClient(A.app)
r = c.post("/api/register", json=dict(name="Ana", email="ana@x.com", password="clave12345", phone="3515550123"))
assert r.status_code == 200 and r.json()["user"]["catalogs"] == [], r.text
H = {"Authorization": "Bearer " + r.json()["token"]}
def new(name): return c.post("/api/catalogs", json=dict(name=name, type="Kiosco"), headers=H)
u = new("Kiosco Ana").json(); assert u["business"] == "Kiosco Ana" and u["catalogs"][0]["slug"] == "kiosco-ana"
assert new("Kiosco Ana").json()["catalogs"][1]["slug"] == "kiosco-ana-2"
assert new("Tercero").status_code == 402                                  # prueba / Pro: 2

def plan(p):
    with db.conn() as k:
        k.execute("UPDATE users SET plan=?, plan_expires_at='2999-01-01 00:00:00', trial_ends_at='2000-01-01 00:00:00'", (p,))
    A._ucache.clear()
plan("negocio")
for i in range(3): assert new(f"Extra {i}").status_code == 200
assert new("Sexto").status_code == 402                                    # Negocio: 5
plan("pro")
assert [k["paused"] for k in c.get("/api/me", headers=H).json()["catalogs"]] == [False, False, True, True, True]
assert c.get("/api/public/kiosco-ana-2").status_code == 200 and c.get("/api/public/extra-0").status_code == 404

p = c.post("/api/products", json=dict(name="Yerba", price=10), headers=H); assert p.status_code == 200, p.text
c.post("/api/products", json=dict(name="Azúcar", price=5), headers=H)
pid = c.get("/api/products", headers=H).json()
pid = next(x["id"] for x in pid if x["name"] == "Yerba")
first = c.get("/api/me", headers=H).json()["catalogs"][0]
r = c.put(f"/api/catalogs/{first['id']}", json=dict(name="Solo yerba", type="Kiosco", slug="solo-yerba", product_ids=[pid]), headers=H)
assert r.status_code == 200, r.text
assert [x["name"] for x in c.get("/api/public/solo-yerba").json()["products"]] == ["Yerba"]
assert len(c.get("/api/public/kiosco-ana-2").json()["products"]) == 2
assert c.put(f"/api/catalogs/{first['id']}/design", json=dict(theme={"title": "Hola"}), headers=H).status_code == 200
assert c.get("/api/public/solo-yerba").json()["store"]["theme"]["title"] == "Hola"
assert c.get("/api/public/kiosco-ana-2").json()["store"]["theme"]["title"] != "Hola"

other = c.post("/api/register", json=dict(name="Luis", email="l@x.com", password="clave12345", phone="3514440000")).json()
assert c.delete(f"/api/catalogs/{first['id']}", headers={"Authorization": "Bearer " + other["token"]}).status_code == 404
plan("free")
assert new("Nada").status_code == 402 and c.get("/api/public/solo-yerba").status_code == 404

with db.conn() as k:                                                      # cuenta de la versión anterior
    uid = k.execute("INSERT INTO users(name,email,phone,password_hash) VALUES ('V','v@x.com','1100000000','x')").lastrowid
    sid = k.execute("INSERT INTO stores(user_id,name,type,slug,theme) VALUES (?,?,?,?,?)", (uid, "Vieja", "Otro", "vieja", '{"title":"Mi tienda"}')).lastrowid
db.init_db(); db.init_db()
with db.conn() as k:
    rows = k.execute("SELECT slug, theme FROM catalogs WHERE store_id=?", (sid,)).fetchall()
assert len(rows) == 1 and rows[0]["slug"] == "vieja" and "Mi tienda" in rows[0]["theme"]
print("catalogs: OK")
