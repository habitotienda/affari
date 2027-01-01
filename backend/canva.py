"""Conector Canva (Canva Connect API): OAuth 2.0 con PKCE y creación de diseños desde el chat del asistente.

Configuración: CANVA_CLIENT_ID y CANVA_CLIENT_SECRET (Canva Developer Portal), con los permisos
asset:read asset:write design:content:write y la URL de retorno <APP_BASE_URL>/api/canva/callback.
Los tokens se guardan cifrados en el servidor; el navegador nunca los ve.
"""
import base64, hashlib, io, json, logging, os, secrets, threading, time
from urllib.parse import urlencode
import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from cryptography.fernet import Fernet, InvalidToken
import database as db, image_store

log = logging.getLogger("affari.canva")
AUTH_URL = "https://www.canva.com/api/oauth/authorize"
API = "https://api.canva.com/rest/v1"
SCOPES = "asset:read asset:write design:content:write"
FORMATS = {"post": (1080, 1080), "historia": (1080, 1920), "banner": (1200, 400), "portada": (1600, 500), "cartel": (1240, 1754)}
COOKIE = "canva_state"
_refresh_lock = threading.Lock()      # el refresh token de Canva sirve una sola vez

SYSTEM = ('Preparás un diseño para Canva. Respondé SOLO JSON: {{"title":"","format":"post","product":"","text":""}}. '
          'format: uno de post, historia, banner, portada, cartel. product: el nombre EXACTO de la lista si el diseño es de un producto, si no "". '
          'text: una frase corta para poner en el diseño, sin inventar precios ni datos.\nProductos: {products}')

class CanvaError(Exception):
    pass

def configured():
    return bool(os.getenv("CANVA_CLIENT_ID") and os.getenv("CANVA_CLIENT_SECRET"))

def redirect_uri(request):
    base = os.getenv("APP_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or str(request.base_url)
    return base.rstrip("/") + "/api/canva/callback"

def _fernet():
    secret = os.getenv("BYOK_SECRET") or os.getenv("JWT_SECRET") or ""
    if not secret:
        raise HTTPException(503, "Falta configurar BYOK_SECRET o JWT_SECRET en el servidor.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))

def _load(uid):
    with db.conn() as c:
        r = c.execute("SELECT data FROM canva_accounts WHERE user_id=?", (uid,)).fetchone()
    try:
        return json.loads(_fernet().decrypt(r[0].encode())) if r else {}
    except (InvalidToken, ValueError):
        return {}

def _save(uid, data):
    enc = _fernet().encrypt(json.dumps(data).encode()).decode()
    with db.conn() as c:
        c.execute("INSERT INTO canva_accounts(user_id,data) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data", (uid, enc))

def _delete(uid):
    with db.conn() as c:
        c.execute("DELETE FROM canva_accounts WHERE user_id=?", (uid,))

def connected(uid):
    return configured() and bool(_load(uid).get("refresh"))

def _token_request(form):
    r = requests.post(API + "/oauth/token", data=form, auth=(os.getenv("CANVA_CLIENT_ID", ""), os.getenv("CANVA_CLIENT_SECRET", "")), timeout=20)
    r.raise_for_status()
    d = r.json()
    return {"access": d["access_token"], "refresh": d["refresh_token"], "expires": time.time() + d.get("expires_in", 3600) - 60}

def access_token(uid):
    with _refresh_lock:
        t = _load(uid)
        if not t.get("refresh"):
            raise CanvaError("Conectá tu cuenta de Canva desde «Conectores».")
        if t["expires"] > time.time():
            return t["access"]
        try:
            t = _token_request({"grant_type": "refresh_token", "refresh_token": t["refresh"]})
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code in (400, 401):
                _delete(uid)
                raise CanvaError("La conexión con Canva venció. Volvé a conectarla desde «Conectores».")
            raise
        _save(uid, t)
        return t["access"]

def _api(token, method, path, **kw):
    headers = {"Authorization": "Bearer " + token, **kw.pop("headers", {})}
    r = requests.request(method, API + path, headers=headers, timeout=30, **kw)
    r.raise_for_status()
    return r.json()

def _upload(token, image, name):
    """Sube la foto del producto a Canva y devuelve el id del recurso."""
    from PIL import Image
    if image_store.is_ours(image):
        image = image_store.fetch_data_url(image)
    im = Image.open(io.BytesIO(base64.b64decode(image.split(";base64,", 1)[1])))
    buf = io.BytesIO(); im.convert("RGBA").save(buf, "PNG")
    meta = json.dumps({"name_base64": base64.b64encode(name[:50].encode()).decode()})
    job = _api(token, "POST", "/asset-uploads", data=buf.getvalue(),
               headers={"Content-Type": "application/octet-stream", "Asset-Upload-Metadata": meta})["job"]
    for _ in range(20):
        if job["status"] != "in_progress":
            break
        time.sleep(1)
        job = _api(token, "GET", f"/asset-uploads/{job['id']}")["job"]
    if job["status"] != "success":
        raise ValueError("Canva no aceptó la foto")
    return job["asset"]["id"]

def product_names(store_id):
    with db.conn() as c:
        return [r["name"] for r in c.execute("SELECT name FROM products WHERE store_id=? ORDER BY id DESC LIMIT 40", (store_id,)).fetchall()]

def create_from_reply(u, reply):
    """Toma el JSON del modelo y crea el diseño. Devuelve (texto para el chat, acciones)."""
    try:
        data = json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
        fmt = data.get("format") if data.get("format") in FORMATS else "post"
        title = str(data.get("title") or "Diseño de Affari").strip()[:200]
        product, text = str(data.get("product") or "").strip(), str(data.get("text") or "").strip()[:200]
    except (ValueError, AttributeError):
        return "No entendí el diseño. Probá así: «Creá en Canva una historia para mi remera».", []
    try:
        token = access_token(u["id"])
        w, h = FORMATS[fmt]
        body = {"type": "type_and_asset", "design_type": {"type": "custom", "width": w, "height": h}, "title": title}
        note = ""
        if product:
            with db.conn() as c:
                r = c.execute("SELECT images FROM products WHERE store_id=? AND lower(name)=lower(?)", (u["store_id"], product)).fetchone()
            images = json.loads(r["images"] or "[]") if r else []
            if images:
                try:
                    body["asset_id"] = _upload(token, images[0], product)
                except Exception:
                    log.exception("No se pudo subir la foto a Canva")
                    note = " No pude subir la foto; agregala desde Canva."
            else:
                note = " Ese producto no tiene foto."
        url = _api(token, "POST", "/designs", json=body)["design"]["urls"]["edit_url"]
    except CanvaError as e:
        return str(e), []
    except (requests.RequestException, KeyError, ValueError):
        log.exception("Falló Canva")
        return "Canva no respondió. Probá de nuevo en un momento.", []
    reply = f"Creé «{title}» ({fmt}, {w}×{h}) en tu Canva.{note}" + (f"\nTexto sugerido: {text}" if text else "")
    return reply, [{"ok": True, "text": "Abrir en Canva", "url": url}]

def make_router(current_user):
    R = APIRouter(prefix="/api/canva")

    @R.get("/status")
    def status(u=Depends(current_user)):
        return {"configured": configured(), "connected": connected(u["id"])}

    @R.post("/connect")
    def connect(request: Request, u=Depends(current_user)):
        if not configured():
            raise HTTPException(503, "Falta configurar CANVA_CLIENT_ID y CANVA_CLIENT_SECRET en el servidor.")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        uri = redirect_uri(request)
        pending = _fernet().encrypt(json.dumps({"uid": u["id"], "state": state, "verifier": verifier}).encode()).decode()
        url = AUTH_URL + "?" + urlencode({"code_challenge": challenge, "code_challenge_method": "s256", "scope": SCOPES,
                                          "response_type": "code", "client_id": os.getenv("CANVA_CLIENT_ID"), "state": state, "redirect_uri": uri})
        res = JSONResponse({"url": url})
        # Cookie HttpOnly: solo el navegador que empezó la conexión puede terminarla
        res.set_cookie(COOKIE, pending, max_age=600, httponly=True, samesite="lax", secure=uri.startswith("https"), path="/api/canva")
        return res

    @R.get("/callback")
    def callback(request: Request, code: str = "", state: str = ""):
        result = "error"
        try:
            p = json.loads(_fernet().decrypt(request.cookies.get(COOKIE, "").encode(), ttl=600))
            if code and secrets.compare_digest(state, p["state"]):
                _save(p["uid"], _token_request({"grant_type": "authorization_code", "code": code,
                                                "code_verifier": p["verifier"], "redirect_uri": redirect_uri(request)}))
                result = "ok"
        except (InvalidToken, requests.RequestException, KeyError, ValueError):
            log.warning("No se completó la conexión con Canva", exc_info=True)
        res = RedirectResponse(f"/?canva={result}#/asistente", status_code=303)
        res.delete_cookie(COOKIE, path="/api/canva")
        return res

    @R.delete("")
    def disconnect(u=Depends(current_user)):
        _delete(u["id"])
        return {"ok": True}

    return R
