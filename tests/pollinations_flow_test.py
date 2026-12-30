"""python tests/pollinations_flow_test.py (SQLite temporal y Pollinations simulado)"""
import json, os, sys, tempfile
os.environ.update(DATABASE_URL="sqlite:///" + tempfile.mktemp(), POLLINATIONS="sk_sin_saldo_000000,sk_buena_0000000000")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from fastapi.testclient import TestClient
import app as A, ai_keys as gk

calls = []
def fake(path, key, payload=None, timeout=None):
    calls.append((key, payload))
    if path == "/account/key":
        return {"valid": True}
    if "sin_saldo" in key:
        raise gk._classify(402, '{"error":{"message":"Insufficient balance"}}')
    if payload["messages"][-1]["role"] == "tool":
        return {"choices": [{"message": {"content": "Listo, cargado."}, "finish_reason": "stop"}]}
    args = json.dumps({"name": "Yerba", "stock": 5, "price": 1000})
    return {"choices": [{"message": {"tool_calls": [{"id": "1", "type": "function", "function": {"name": "create_product", "arguments": args}}]}, "finish_reason": "tool_calls"}]}
gk._request = fake

c = TestClient(A.app)
t = c.post("/api/register", json=dict(name="Ana", business="Kiosco", business_type="Kiosco", email="a@x.com", password="clave1234", phone="1155551234")).json()["token"]
H = {"Authorization": "Bearer " + t}
r = c.post("/api/ai/chat", json={"message": "cargá 5 yerbas a 1000"}, headers=H).json()
assert r["reply"] == "Listo, cargado.", r
assert any(p["name"] == "Yerba" for p in c.get("/api/products", headers=H).json())
assert calls[0][1]["tools"] and calls[0][1]["model"] == "openai" and gk.cooling("sk_sin_saldo_000000")
assert c.post("/api/ai/keys", json={"key": "AIzaViejaDeGoogle000000000"}, headers=H).status_code == 400
assert c.post("/api/ai/keys", json={"key": "sk_propia_0000000000"}, headers=H).status_code == 200
assert not gk.ordered_keys(["gsk_vieja_000000"]) == ["gsk_vieja_000000"]
print("pollinations: OK")
