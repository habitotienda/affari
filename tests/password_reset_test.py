"""python tests/password_reset_test.py (usa SQLite temporal y simula Brevo)"""
import os, sys, tempfile
os.environ.update(DATABASE_URL="sqlite:///" + tempfile.mktemp(), BREVO="prueba", BREVO_SENDER="a@b.com", APP_BASE_URL="https://ej.com")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from fastapi.testclient import TestClient
import app as A, password_reset as pr

sent = []
pr._brevo = lambda path, body=None: sent.append(body) or {}
c = TestClient(A.app)
c.post("/api/register", json=dict(name="Ana", business="Kiosco", business_type="Kiosco", email="ana@x.com", password="vieja1234", phone="1155551234"))
assert c.post("/api/auth/forgot", json={"email": "nadie@x.com"}).status_code == 200 and not sent
assert c.post("/api/auth/forgot", json={"email": "ANA@x.com"}).status_code == 200 and len(sent) == 1
token = sent[0]["htmlContent"].split("https://ej.com/#reset=")[1].split('"')[0]
assert c.get("/api/me", headers={"Authorization": "Bearer " + token}).status_code == 401
assert c.post("/api/auth/reset", json={"token": token, "password": "corta"}).status_code == 400
assert c.post("/api/auth/reset", json={"token": token, "password": "nueva1234"}).status_code == 200
assert c.post("/api/auth/reset", json={"token": token, "password": "otra12345"}).status_code == 400
assert c.post("/api/login", json={"identifier": "ana@x.com", "password": "nueva1234"}).status_code == 200
codes = [c.post("/api/auth/forgot", json={"email": "ana@x.com"}).status_code for _ in range(3)]
assert codes[-1] == 429, codes
print("password_reset: OK")
