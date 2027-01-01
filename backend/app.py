import base64, hashlib, io, json, logging, os, re, threading, time
from datetime import datetime, timedelta
from typing import Optional
from fastapi import FastAPI, HTTPException, Depends, Header, Request, Query, BackgroundTasks
from fastapi.responses import FileResponse, Response, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from PIL import Image, ImageOps
from dotenv import load_dotenv
import database as db
import auth_handler as auth
import reports, exporters, operations as ops, movements, balance, quotes, ai_agent, cf_images, hours as hrs, google_auth, billing, treinta_import, image_store, password_reset, receipts

load_dotenv()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
app = FastAPI(title="Affari API")
app.add_middleware(GZipMiddleware, minimum_size=700)      # los JSON (listados, reportes) viajan comprimidos

@app.middleware("http")
async def server_timing(request, call_next):
    """Cabecera Server-Timing: en el navegador (F12 > Network > Timing) se ve cuánto tardó el servidor en cada pedido, para separar «base de datos lenta» de «red lenta»."""
    t0 = time.perf_counter()
    resp = await call_next(request)
    resp.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - t0) * 1000:.0f}"
    return resp

db.init_db()
with db.conn() as _c:
    billing.migrate(_c)

DEFAULT_TPL = ("Hola {cliente}! Te escribimos de {negocio}. Tenés un saldo pendiente de {saldo}. "
               "¿Cuándo podés acercarte o transferirnos? ¡Gracias!")
METHODS = ops.PAY_METHODS            # Efectivo, Transferencia, Tarjeta
DEFAULT_THEME = {"imgRatio": "portrait", "imgFit": "cover", "density": "normal", "deskCols": 0, "titleSize": "m", "showDesc": True, "showStock": False, "btnShape": "auto", "cardAlign": "left", "priceStyle": "plain", "custom": {},
                 "bg": "#F8FAFC", "accent": "#10B981", "text": "#0F172A", "title": "", "description": "", "banner": "",
                 "font": "modern", "radius": "round", "cols": 2, "open": True, "delivery": False, "optPickup": True, "optDelivery": False,
                 # Editor visual (parte 3)
                 "pattern": "none", "patColor": "", "patOpacity": 24, "patAnimate": True,
                 "headColor": "", "priceColor": "", "cardColor": "",
                 "cardStyle": "solid", "logoShape": "rounded", "heroAlign": "left", "addLabel": "Agregar", "footer": "",
                 # Imágenes propias del comercio (p. ej. hechas en Canva): fondo, portada y banners promocionales
                 "patSpeed": 2, "bgImg": "", "bgImgMode": "cover", "bgImgDim": 35, "coverImg": "", "coverDim": 30, "promos": []}
PATTERNS = ("none", "dots", "grid", "diagonal", "scales", "grain", "bubbles", "aurora", "mesh", "sparkles", "waves")
MAX_PROMOS = 5
MAX_THEME_IMG = 1_600_000          # caracteres base64 por imagen (≈1,2 MB); el navegador ya las reduce antes de enviarlas
MEDIA_KEYS = ("bgImg", "coverImg")
DESIGN_URL = re.compile(r"^/assets/designs/[a-z0-9-]{1,40}\.svg$")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
IMG = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$")

def _keep_img(v, old):
    """Imagen del tema: una imagen nueva (data:image/…) se acepta; la URL /api/media/… que devuelve la API significa «dejar la que ya estaba»."""
    if isinstance(v, str) and v.startswith("data:"):
        if len(v) > MAX_THEME_IMG or not IMG.match(v):
            raise HTTPException(400, "Las imágenes del catálogo deben ser PNG, JPG o WebP y pesar menos de 1,2 MB.")
        return v
    if isinstance(v, str) and DESIGN_URL.match(v):          # diseño incluido en la app (galería)
        return v
    if image_store.is_ours(v):                              # imagen ya subida a Supabase Storage
        return v
    if isinstance(v, str) and v.startswith("/api/media/") and isinstance(old, str) and (old.startswith("data:") or image_store.is_ours(old)):
        return old
    return ""

def clean_theme(t, old=None):
    """Valida el diseño del catálogo: solo valores conocidos, nunca HTML/CSS libre. `old` = tema ya guardado (para conservar imágenes sin reenviarlas)."""
    old = old or {}
    o = dict(DEFAULT_THEME)
    for k in ("bg", "accent", "text"):
        if isinstance(t.get(k), str) and HEX.match(t[k]):
            o[k] = t[k].lower()
    for k, n in (("title", 80), ("description", 300), ("banner", 140)):
        o[k] = str(t.get(k) or "").strip()[:n]
    if t.get("font") in ("modern", "classic", "tech", "elegant", "friendly", "bold"): o["font"] = t["font"]
    if t.get("radius") in ("sharp", "round", "industrial"): o["radius"] = t["radius"]
    if t.get("cols") in (1, 2, 3): o["cols"] = t["cols"]          # 3 = lista horizontal
    for k, allowed in (("imgRatio", ("square", "portrait", "landscape")), ("imgFit", ("cover", "contain")),
                       ("density", ("compact", "normal", "roomy")), ("titleSize", ("s", "m", "l")), ("deskCols", (0, 3, 4, 5))):
        o[k] = t[k] if t.get(k) in allowed else o.get(k, allowed[0])
    for k in ("open", "delivery", "patAnimate", "showDesc", "showStock"):
        o[k] = bool(t.get(k, o[k]))
    # Formas de entrega que ofrece el comercio. Siempre queda al menos una (si apaga las dos, se mantiene el retiro).
    o["optPickup"] = bool(t.get("optPickup", True))
    o["optDelivery"] = bool(t.get("optDelivery", False))
    if not o["optPickup"] and not o["optDelivery"]:
        o["optPickup"] = True
    # Colores opcionales: "" = automático
    for k in ("patColor", "headColor", "priceColor", "cardColor"):
        v = t.get(k)
        o[k] = v.lower() if isinstance(v, str) and HEX.match(v) else ""
    if t.get("pattern") in PATTERNS: o["pattern"] = t["pattern"]
    try:
        o["patOpacity"] = max(8, min(60, int(t.get("patOpacity", o["patOpacity"]))))
    except (TypeError, ValueError):
        pass
    for k, allowed in (("cardStyle", ("solid", "glass", "outline", "soft")), ("logoShape", ("rounded", "circle", "square")), ("heroAlign", ("left", "center"))):
        if t.get(k) in allowed: o[k] = t[k]
    if t.get("patSpeed") in (1, 2, 3): o["patSpeed"] = t["patSpeed"]
    if t.get("bgImgMode") in ("cover", "tile"): o["bgImgMode"] = t["bgImgMode"]
    for k, lo, hi in (("bgImgDim", 0, 85), ("coverDim", 0, 70)):
        try:
            o[k] = max(lo, min(hi, int(t.get(k, o[k]))))
        except (TypeError, ValueError):
            pass
    for k in MEDIA_KEYS:
        o[k] = _keep_img(t.get(k), old.get(k))
    old_p = old.get("promos") if isinstance(old.get("promos"), list) else []
    raw_p = t.get("promos") if isinstance(t.get("promos"), list) else []
    o["promos"] = [x for x in (_keep_img(v, _promo_old(v, old_p)) for v in raw_p[:MAX_PROMOS]) if x]
    for k, ok in (("btnShape", ("auto", "pill", "square")), ("cardAlign", ("left", "center")), ("priceStyle", ("plain", "tag"))):
        if t.get(k) in ok: o[k] = t[k]
    cu = t.get("custom") if isinstance(t.get("custom"), dict) else {}      # ajustes «tocando la tienda»: solo claves y valores simples
    o["custom"] = {k: str(v) for k, v in list(cu.items())[:400]
                   if re.fullmatch(r"[a-z]{1,10}(-\d{1,9})?\.[a-z]{1,10}", str(k)) and re.fullmatch(r"#[0-9a-fA-F]{6}|-?\d{1,3}|[a-z]{1,12}", str(v))}
    o["addLabel"] = str(t.get("addLabel") or "").strip()[:16] or "Agregar"
    o["footer"] = str(t.get("footer") or "").strip()[:160]
    return o

MEDIA_URL = re.compile(r"^/api/media/\d+/(bgImg|coverImg|p\d)\?v=[0-9a-f]{0,12}$")

def _promo_old(v, old_p):
    """Un banner ya guardado llega como /api/media/<tienda>/p<n>?v=…: busca la imagen original por su posición."""
    m = re.match(r"^/api/media/\d+/p(\d)\?v=", v) if isinstance(v, str) else None
    return old_p[int(m.group(1))] if m and int(m.group(1)) < len(old_p) else None

def _vers(data):
    return hashlib.md5(data.encode()).hexdigest()[:8]

def theme_view(theme, store_id):
    """El tema que viaja al navegador: las imágenes (base64) se reemplazan por URLs cacheables /api/media/…, así la página no carga megas de JSON."""
    o = dict(theme)
    for k in MEDIA_KEYS:
        if str(o.get(k) or "").startswith("data:"):
            o[k] = f"/api/media/{store_id}/{k}?v={_vers(o[k])}"
    o["promos"] = [f"/api/media/{store_id}/p{i}?v={_vers(v)}" if str(v).startswith("data:") else v for i, v in enumerate(o.get("promos") or [])]
    return o

def parse_theme(raw):
    try:
        saved = json.loads(raw or "{}")
        t = {**DEFAULT_THEME, **saved}
        if "optDelivery" not in saved:        # catálogos anteriores: el envío seguía al interruptor viejo «delivery»
            t["optDelivery"] = bool(saved.get("delivery"))
        return t
    except ValueError:
        return dict(DEFAULT_THEME)

def parse_images(raw):
    try:
        return json.loads(raw or "[]")
    except ValueError:
        return []

# ---------- Modelos ----------
class RegisterIn(BaseModel):
    name: str; email: str; password: str; phone: str

class LoginIn(BaseModel):
    identifier: str; password: str

class ProductIn(BaseModel):
    name: str; description: str = ""; price: float = 0; cost: float = 0
    stock: int = 0; min_stock: int = 5; active: bool = True
    category: str = ""; images: list[str] = []
    promo_price: Optional[float] = None; promo_end: Optional[str] = None      # None = no tocar la promo

class ComboIn(BaseModel):
    ids: list[int]; name: str; price: float

class SaleIn(BaseModel):
    concept: str = ""; amount: Optional[float] = None; method: str = "Efectivo"
    kind: str = "entrada"; product_id: Optional[int] = None; qty: int = 1; variant_id: Optional[int] = None
    date: str = ""; supplier: str = ""      # date: AAAA-MM-DD si se hizo otro día · supplier: proveedor del gasto (texto, opcional)

class CartItemIn(BaseModel):
    product_id: int; variant_id: Optional[int] = None; qty: int = 1; price: Optional[float] = None

class CartSaleIn(BaseModel):
    items: list[CartItemIn]; method: str = "Efectivo"; paid: bool = True
    discount: float = 0; client_id: Optional[int] = None; client_name: str = ""; client_phone: str = ""
    concept: str = ""; note: str = ""; date: str = ""      # date: AAAA-MM-DD, solo si la venta se hizo otro día (vacío = ahora)

class FiadoIn(BaseModel):
    client_id: Optional[int] = None; name: str = ""; phone: str = ""
    amount: Optional[float] = None; concept: str = ""; product_id: Optional[int] = None; qty: int = 1; variant_id: Optional[int] = None

class PayIn(BaseModel):
    amount: float; method: str = "Efectivo"

class StockIn(BaseModel):
    qty: int

class DesignIn(BaseModel):
    theme: dict; logo: Optional[str] = None  # logo: None = sin cambios, "" = quitar

class StoreIn(BaseModel):
    name: str; type: str; reminder_tpl: str = ""

class CatalogIn(BaseModel):
    name: str; type: str = "Otro"; slug: str = ""

# ---------- Auth ----------
def user_catalogs(c, store_id, limit):
    """Si bajó de plan, los catálogos que exceden el cupo quedan en pausa (se conservan los primeros)."""
    rows = c.execute("SELECT id, name, type, slug, theme, logo FROM catalogs WHERE store_id=? ORDER BY id", (store_id,)).fetchall()
    return [{"id": r["id"], "name": r["name"], "type": r["type"], "slug": r["slug"], "logo": r["logo"],
             "theme": theme_view(parse_theme(r["theme"]), r["id"]), "paused": i >= limit} for i, r in enumerate(rows)]

def load_user(c, uid, logo=False):
    """El logo (base64, hasta 300 KB) solo se trae cuando de verdad se devuelve al navegador: no en cada request autenticado."""
    u = c.execute(f"""SELECT u.id, u.name, u.email, u.phone, s.id AS store_id, s.name AS business, s.type AS business_type,
                            s.reminder_tpl, s.hours, u.created_at, u.plan, u.plan_expires_at, u.trial_ends_at, u.sub_status, u.sub_next_charge, {"u.photo" if logo else "NULL"} AS photo FROM users u JOIN stores s ON s.user_id = u.id WHERE u.id = ?""", (uid,)).fetchone()
    if not u:
        return None
    u = dict(u); u["reminder_tpl"] = u["reminder_tpl"] or DEFAULT_TPL
    u["billing"] = billing.access(u)          # plan efectivo: VIP / pago / prueba / gratis
    if logo:                                  # solo cuando el usuario viaja al navegador (temas y logos son pesados)
        u["catalogs"] = user_catalogs(c, u["store_id"], u["billing"]["catalog_limit"])
    u["hours"] = hrs.parse_hours(u["hours"])
    return u

def public_user(u):
    return {**{k: u[k] for k in ("id", "name", "email", "phone", "business", "business_type", "reminder_tpl", "photo", "hours", "catalogs")}, "billing": u["billing"]}

_ucache, _ucache_lock, USER_TTL = {}, threading.Lock(), 20

def forget_user(uid):
    with _ucache_lock:
        _ucache.pop(uid, None)

def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "No autenticado")
    uid = auth.decode_token(authorization[7:])
    if not uid:
        raise HTTPException(401, "Tu sesión venció. Ingresá de nuevo.")
    now = time.time()
    with _ucache_lock:
        hit = _ucache.get(uid)
    if hit and now - hit[0] < USER_TTL:          # evita una consulta a la base por cada request del mismo usuario
        return dict(hit[1])
    with db.conn() as c:
        u = load_user(c, uid)
    if not u:
        raise HTTPException(401, "Usuario inexistente")
    with _ucache_lock:
        if len(_ucache) > 500: _ucache.clear()
        _ucache[uid] = (now, u)
    return dict(u)

@app.middleware("http")
async def paywall(request, call_next):
    """Bloqueo de funciones avanzadas en el servidor (el candado del navegador es solo cosmético): responde 402 si el plan no las incluye."""
    feature = billing.gate_for(request.url.path) if request.method != "OPTIONS" else None
    if feature:
        try:
            u = await run_in_threadpool(current_user, request.headers.get("authorization"))
        except HTTPException:
            return await call_next(request)        # sin sesión válida: el endpoint responde su 401 de siempre
        if not billing.allows(u["billing"], feature):
            return JSONResponse({"detail": billing.LOCK_MSG}, status_code=402)
    return await call_next(request)

@app.post("/api/register")
def register(d: RegisterIn):
    if not d.name.strip():
        raise HTTPException(400, "Completá tu nombre.")
    if len(d.password) < 8:
        raise HTTPException(400, "La contraseña debe tener al menos 8 caracteres.")
    if "@" not in d.email:
        raise HTTPException(400, "Ingresá un email válido.")
    phone = re.sub(r"\D", "", d.phone or "")
    if not 8 <= len(phone) <= 15:
        raise HTTPException(400, "El teléfono / WhatsApp es obligatorio. Ingresalo con código de área.")
    with db.conn() as c:
        if c.execute("SELECT 1 FROM users WHERE email = ? OR substr(phone, -10) = substr(?, -10)", (d.email.lower(), phone)).fetchone():
            raise HTTPException(409, "Ya existe una cuenta con ese email o teléfono.")
        uid = c.execute("INSERT INTO users(name,email,phone,password_hash,trial_ends_at) VALUES (?,?,?,?,?)",
                        (d.name.strip(), d.email.lower(), phone, auth.hash_password(d.password), billing.trial_end_str())).lastrowid
        # El negocio toma nombre y rubro al crear el primer catálogo
        c.execute("INSERT INTO stores(user_id,name,type,catalogs_ready) VALUES (?,?,?,1)", (uid, d.name.strip(), "Otro"))
        user = public_user(load_user(c, uid, logo=True))
    return {"token": auth.create_token(uid), "user": user}

@app.post("/api/login")
def login(d: LoginIn):
    ident = d.identifier.strip().lower()
    with db.conn() as c:
        u = c.execute("SELECT id, password_hash FROM users WHERE email = ? OR substr(phone, -10) = substr(?, -10)",
                      (ident, re.sub(r"\D", "", d.identifier) or "-")).fetchone()
        if not u or not auth.verify_password(d.password, u["password_hash"]):
            raise HTTPException(401, "Email, teléfono o contraseña incorrectos.")
        user = public_user(load_user(c, u["id"], logo=True))
    return {"token": auth.create_token(u["id"]), "user": user}

class ForgotIn(BaseModel):
    email: str

class ResetIn(BaseModel):
    token: str; password: str

@app.post("/api/auth/forgot")
def forgot_password(d: ForgotIn, request: Request, tasks: BackgroundTasks):
    email = d.email.strip().lower()
    if "@" not in email or len(email) > 254:
        raise HTTPException(400, "Ingresá un email válido.")
    if not password_reset.api_key():
        raise HTTPException(503, "La recuperación por email todavía no está configurada.")
    ip = request.client.host if request.client else "?"
    if not password_reset.allow("ip:" + ip, 10) or not password_reset.allow("mail:" + email, 3):
        raise HTTPException(429, "Pediste demasiados enlaces. Probá de nuevo en una hora.")
    tasks.add_task(password_reset.send_link, email)
    return {"ok": True}

@app.post("/api/auth/reset")
def reset_password(d: ResetIn):
    if len(d.password) < 8 or len(d.password.encode()) > 72:
        raise HTTPException(400, "La contraseña debe tener entre 8 y 72 caracteres.")
    if not password_reset.change_password(d.token, d.password):
        raise HTTPException(400, "El enlace venció o ya se usó. Pedí uno nuevo.")
    return {"ok": True}

class PhotoIn(BaseModel):
    photo: str = ""                # "" = quitar la foto

@app.put("/api/me/photo")
def set_photo(d: PhotoIn, u=Depends(current_user)):
    if d.photo and (len(d.photo) > 200_000 or not IMG.match(d.photo)):
        raise HTTPException(400, "La foto debe ser PNG, JPG o WebP y pesar poco.")
    with db.conn() as c:
        c.execute("UPDATE users SET photo = ? WHERE id = ?", (d.photo or None, u["id"]))
    forget_user(u["id"])
    return {"photo": d.photo}

class NameIn(BaseModel):
    name: str

@app.put("/api/me/name")
def set_name(d: NameIn, u=Depends(current_user)):
    name = " ".join(d.name.split())[:60]
    if not name:
        raise HTTPException(400, "Completá tu nombre.")
    with db.conn() as c:
        c.execute("UPDATE users SET name = ? WHERE id = ?", (name, u["id"]))
    forget_user(u["id"])
    return {"name": name}

@app.get("/api/me")
def me(u=Depends(current_user)):
    with db.conn() as c:
        return public_user(load_user(c, u["id"], logo=True))

@app.put("/api/store")
def update_store(d: StoreIn, u=Depends(current_user)):
    if not d.name.strip():
        raise HTTPException(400, "El negocio necesita un nombre.")
    with db.conn() as c:
        c.execute("UPDATE stores SET name=?, type=?, reminder_tpl=? WHERE id=?",
                  (d.name.strip(), d.type, d.reminder_tpl.strip() or None, u["store_id"]))
        forget_user(u["id"])
        return public_user(load_user(c, u["id"], logo=True))

# ---------- Catálogos ----------
def catalog_fields(c, d, catalog_id=None):
    """Valida nombre, rubro, enlace y productos elegidos. Sin enlace se genera uno a partir del nombre."""
    name, slug = d.name.strip()[:80], d.slug.strip().lower()
    if not name:
        raise HTTPException(400, "Poné un nombre para el catálogo.")
    if not slug:
        slug = db.unique_slug(c, name, catalog_id)
        slug = slug if len(slug) >= 3 else db.unique_slug(c, f"tienda {slug}", catalog_id)
    if not re.fullmatch(r"[a-z0-9-]{3,40}", slug):
        raise HTTPException(400, "El enlace solo puede tener letras minúsculas, números y guiones (3 a 40).")
    if c.execute("SELECT 1 FROM catalogs WHERE slug=? AND id IS NOT ?", (slug, catalog_id)).fetchone():
        raise HTTPException(409, "Ese enlace ya está en uso. Probá con otro.")
    return name, d.type.strip()[:40] or "Otro", slug

def own_catalog(c, u, cid):
    r = c.execute("SELECT id, theme FROM catalogs WHERE id=? AND store_id=?", (cid, u["store_id"])).fetchone()
    if not r:
        raise HTTPException(404, "Ese catálogo no existe.")
    return r

def fresh_user(c, u):
    forget_user(u["id"])
    return public_user(load_user(c, u["id"], logo=True))

@app.post("/api/catalogs")
def create_catalog(d: CatalogIn, u=Depends(current_user)):
    limit = u["billing"]["catalog_limit"]
    with db.conn() as c:
        c.execute("UPDATE stores SET catalogs_ready=1 WHERE id=?", (u["store_id"],))   # bloquea la fila: dos pedidos a la vez no superan el cupo
        n = c.execute("SELECT COUNT(*) FROM catalogs WHERE store_id=?", (u["store_id"],)).fetchone()[0]
        if n >= limit:
            raise HTTPException(402, f"Tu plan permite hasta {limit} catálogos.")
        name, kind, slug = catalog_fields(c, d)
        c.execute("INSERT INTO catalogs(store_id,name,type,slug) VALUES (?,?,?,?)", (u["store_id"], name, kind, slug))
        if n == 0:                                 # el primer catálogo le pone nombre y rubro al negocio, si todavía no los eligió
            c.execute("UPDATE stores SET name=?, type=? WHERE id=? AND name=? AND type='Otro'", (name, kind, u["store_id"], u["name"]))
        return fresh_user(c, u)

@app.put("/api/catalogs/{cid}")
def update_catalog(cid: int, d: CatalogIn, u=Depends(current_user)):
    with db.conn() as c:
        own_catalog(c, u, cid)
        name, kind, slug = catalog_fields(c, d, cid)
        c.execute("UPDATE catalogs SET name=?, type=?, slug=? WHERE id=?", (name, kind, slug, cid))
        return fresh_user(c, u)

@app.delete("/api/catalogs/{cid}")
def delete_catalog(cid: int, u=Depends(current_user)):
    with db.conn() as c:
        own_catalog(c, u, cid)
        c.execute("DELETE FROM catalogs WHERE id=?", (cid,))
        return fresh_user(c, u)

@app.put("/api/catalogs/{cid}/design")
def save_design(cid: int, d: DesignIn, u=Depends(current_user)):
    with db.conn() as c:
        row = own_catalog(c, u, cid)
    theme = clean_theme(d.theme, parse_theme(row["theme"]))
    logo = d.logo
    if logo and not image_store.is_ours(logo) and (len(logo) > 300_000 or not IMG.match(logo)):
        raise HTTPException(400, "El logo debe ser una imagen PNG, JPG o WebP de hasta 300 KB.")
    try:                                                    # imágenes nuevas (data URL) -> WebP en Supabase; en la base solo queda la URL
        theme = json.dumps(image_store.persist_theme(theme, u["store_id"]))
        logo = image_store.persist_logo(logo, u["store_id"]) if logo else logo
    except image_store.ImageStoreError as e:
        log_img.warning("diseño: %s", e)
        raise HTTPException(502, "No pudimos guardar las imágenes del catálogo. Probá de nuevo en un momento.")
    with db.conn() as c:
        if d.logo is None:
            c.execute("UPDATE catalogs SET theme=? WHERE id=?", (theme, cid))
        else:
            c.execute("UPDATE catalogs SET theme=?, logo=? WHERE id=?", (theme, logo or None, cid))
        return fresh_user(c, u)

class HoursIn(BaseModel):
    hours: dict

@app.put("/api/store/hours")
def save_hours(d: HoursIn, u=Depends(current_user)):
    """Horarios de atención: días y franjas (apertura/cierre). La tienda pública calcula «Abierto ahora / Cerrado» con esto."""
    try:
        h = hrs.clean_hours(d.hours)
    except ValueError as e:
        raise HTTPException(400, str(e))
    with db.conn() as c:
        c.execute("UPDATE stores SET hours=? WHERE id=?", (json.dumps(h), u["store_id"]))
        forget_user(u["id"])
        return public_user(load_user(c, u["id"], logo=True))

# ---------- Dashboard y caja ----------
@app.get("/api/dashboard")
def dashboard(u=Depends(current_user)):
    sid = u["store_id"]
    day = "date(created_at) = date('now','localtime')"
    sale = f"kind IN ('entrada','fiado') AND is_payment=0 AND {day}"
    flow = lambda m: f"SUM(CASE WHEN {day} AND method='{m}' THEN (CASE WHEN kind='entrada' THEN amount WHEN kind='salida' THEN -amount ELSE 0 END) ELSE 0 END)"
    with db.conn() as c:
        # Una sola consulta con todos los números: cada ida y vuelta a Supabase cuesta, así que se juntan
        k = c.execute(f"""SELECT SUM(CASE WHEN {sale} THEN amount ELSE 0 END), COUNT(DISTINCT CASE WHEN {sale} THEN COALESCE(ticket, CAST(id AS TEXT)) END),
                                 {flow('Efectivo')}, {flow('Transferencia')}, {flow('Tarjeta')}, SUM(CASE WHEN {sale} THEN amount-cost ELSE 0 END),
                                 (SELECT SUM(balance) FROM clients WHERE store_id=?), (SELECT COUNT(*) FROM clients WHERE store_id=? AND balance>0),
                                 (SELECT SUM(balance) FROM suppliers WHERE store_id=?)
                          FROM sales WHERE store_id=? AND voided_at IS NULL""", (sid, sid, sid, sid)).fetchone()
        moves = recent_sales(c, sid, 8)
        low = ops.low_stock(c, sid, 6)
    n = lambda v: v or 0
    return {"kpis": {"sales_today": n(k[0]), "sales_count": int(n(k[1])), "cash": n(k[2]), "transfer": n(k[3]), "card": n(k[4]), "payable": n(k[8]),
                     "fiados": n(k[6]), "fiados_clients": int(n(k[7])), "profit": n(k[5])},
            "movements": moves, "low_stock": low}

take_product = ops.take_product      # descuenta stock del producto o de su variante

def recent_sales(c, sid, limit):
    return ops.grouped_sales(c, sid, "", (), limit)

@app.get("/api/sales")
def list_sales(limit: int = 100, u=Depends(current_user)):
    with db.conn() as c:
        return recent_sales(c, u["store_id"], min(max(limit, 1), 500))

def sale_when(date_str):
    """'AAAA-MM-DD' → 'AAAA-MM-DD 12:00:00' (para ventas/gastos hechos otro día). Vacío → None (se usa la hora actual)."""
    if not date_str:
        return None
    try:
        day = datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "La fecha no es válida.")
    if day.date() > (datetime.now() + timedelta(days=1)).date():     # +1 día de margen por la diferencia horaria con el celular
        raise HTTPException(400, "La fecha no puede ser futura.")
    if day.year < 2000:
        raise HTTPException(400, "La fecha no es válida.")
    return day.strftime("%Y-%m-%d") + " 12:00:00"

@app.post("/api/sales")
def add_sale(d: SaleIn, u=Depends(current_user)):
    if d.kind not in ("entrada", "salida") or d.method not in METHODS:
        raise HTTPException(400, "Tipo de movimiento o medio de pago inválido.")
    concept, amount, cost, item = d.concept.strip(), d.amount, 0, (None, None, 0)
    when = sale_when(d.date)
    with db.conn() as c:
        if d.product_id and d.kind == "entrada":
            p, cost = take_product(c, u["store_id"], d.product_id, d.qty, d.variant_id)
            item = (p["id"], p["name"], d.qty)
            amount = amount or p["price"] * d.qty
            concept = concept or f"{d.qty} × {p['label']}"
        if not amount or amount <= 0:
            raise HTTPException(400, "El monto debe ser mayor a cero.")
        concept = concept or ("Venta" if d.kind == "entrada" else "Gasto")
        supplier = re.sub(r"\s+", " ", d.supplier or "").strip()[:60]
        if supplier and d.kind == "salida":          # sin supplier_id a propósito: así sigue contando como gasto del período en los reportes
            concept = f"{concept[:90]} · Proveedor: {supplier}"
        cols, vals = "store_id,kind,concept,amount,cost,method,product_id,product_name,qty", [u["store_id"], d.kind, concept, amount, cost, d.method, *item]
        if when:
            cols += ",created_at"; vals.append(when)
        c.execute(f"INSERT INTO sales({cols}) VALUES ({','.join('?' * len(vals))})", vals)
    return {"ok": True}

@app.post("/api/sales/cart")
def add_cart_sale(d: CartSaleIn, u=Depends(current_user)):
    """Venta con varios productos, descuento y cliente. Una fila de caja por producto (las estadísticas por producto siguen andando);
    el descuento se reparte en proporción. Si no está pagada, queda como fiado del cliente."""
    if not d.items or len(d.items) > 60:
        raise HTTPException(400, "Agregá al menos un producto.")
    if d.method not in METHODS:
        raise HTTPException(400, "Medio de pago inválido.")
    sid, phone = u["store_id"], re.sub(r"\D", "", d.client_phone or "")
    when = sale_when(d.date)
    with db.conn() as c:
        cl = c.execute("SELECT * FROM clients WHERE id=? AND store_id=?", (d.client_id, sid)).fetchone() if d.client_id else None
        name = d.client_name.strip()[:100]
        if not cl and (name or not d.paid):
            if not name:
                raise HTTPException(400, "Elegí el cliente: una venta a deuda necesita uno.")
            if not d.paid and not 8 <= len(phone) <= 15:
                raise HTTPException(400, "El teléfono / WhatsApp del cliente es obligatorio para anotar una deuda.")
            cid = c.execute("INSERT INTO clients(store_id,name,phone) VALUES (?,?,?)", (sid, name, phone)).lastrowid
            cl = c.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
        if cl and not d.paid and 8 <= len(phone) <= 15 and phone != cl["phone"]:
            c.execute("UPDATE clients SET phone=? WHERE id=?", (phone, cl["id"]))
        lines = []
        for it in d.items:
            p, cost = take_product(c, sid, it.product_id, it.qty, it.variant_id)
            unit = it.price if it.price is not None and it.price >= 0 else p["price"]
            lines.append({"name": p["label"], "pid": p["id"], "pname": p["name"], "vname": p.get("variant_name"), "qty": it.qty, "unit": round(unit, 2), "cost": cost, "line": round(unit * it.qty, 2)})
        subtotal = round(sum(l["line"] for l in lines), 2)
        disc = round(min(max(d.discount, 0), subtotal), 2)
        if subtotal - disc <= 0:
            raise HTTPException(400, "El total de la venta debe ser mayor a cero.")
        left, concept = disc, d.concept.strip()[:120]
        ticket = os.urandom(6).hex() if len(lines) > 1 else None     # une los productos que se vendieron juntos
        first_id = None
        for n, l in enumerate(lines):
            share = left if n == len(lines) - 1 else round(disc * l["line"] / subtotal, 2)
            left = round(left - share, 2)
            amount = round(l["line"] - share, 2)
            text = f"{l['qty']} × {l['name']}"
            if concept:
                text = f"{concept} · {text}"
            kind, method = ("entrada", d.method) if d.paid else ("fiado", "Fiado")
            if not d.paid:
                text = f"Fiado: {cl['name']} ({text})"
            cols, vals = "store_id,client_id,kind,concept,amount,cost,method,product_id,product_name,qty,variant_name", [sid, cl["id"] if cl else None, kind, text, amount, l["cost"], method, l["pid"], l["pname"], l["qty"], l["vname"]]
            if ticket:
                cols += ",ticket,ticket_concept"; vals += [ticket, concept]
            if share:
                cols += ",discount"; vals.append(share)
            if n == 0:
                cols += ",receipt_note,receipt_concept"; vals += [d.note.strip()[:300], concept]
            if when:
                cols += ",created_at"; vals.append(when)
            rid = c.execute(f"INSERT INTO sales({cols}) VALUES ({','.join('?' * len(vals))})", vals).lastrowid
            first_id = first_id or rid
        if not d.paid:
            c.execute("UPDATE clients SET balance = balance + ? WHERE id=?", (subtotal - disc, cl["id"]))
    return {"ok": True, "number": first_id, "subtotal": subtotal, "discount": disc, "total": round(subtotal - disc, 2),
            "client": ({"id": cl["id"], "name": cl["name"], "phone": cl["phone"]} if cl else None),
            "items": [{"name": l["name"], "qty": l["qty"], "unit": l["unit"]} for l in lines]}

# ---------- Fiados ----------
@app.get("/api/clients")
def list_clients(u=Depends(current_user)):
    with db.conn() as c:
        rows = c.execute("""SELECT cl.id, cl.name, cl.phone, cl.balance, cl.email, cl.cuit, cl.address, cl.notes,
                            (SELECT MAX(created_at) FROM sales s WHERE s.client_id = cl.id AND s.voided_at IS NULL) AS last_move
                            FROM clients cl WHERE cl.store_id=? ORDER BY cl.balance DESC, cl.name""", (u["store_id"],)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/fiados")
def add_fiado(d: FiadoIn, u=Depends(current_user)):
    sid, phone = u["store_id"], re.sub(r"\D", "", d.phone or "")
    with db.conn() as c:
        cl = c.execute("SELECT * FROM clients WHERE id=? AND store_id=?", (d.client_id, sid)).fetchone() if d.client_id else None
        if not cl:
            if not d.name.strip():
                raise HTTPException(400, "Indicá el nombre del cliente.")
            if not 8 <= len(phone) <= 15:
                raise HTTPException(400, "El teléfono / WhatsApp del cliente es obligatorio para el recordatorio de cobro.")
            cid = c.execute("INSERT INTO clients(store_id,name,phone) VALUES (?,?,?)", (sid, d.name.strip(), phone)).lastrowid
            cl = c.execute("SELECT * FROM clients WHERE id=?", (cid,)).fetchone()
        elif phone and phone != cl["phone"]:
            c.execute("UPDATE clients SET phone=? WHERE id=?", (phone, cl["id"]))
        amount, cost, concept, item = d.amount, 0, d.concept.strip(), (None, None, 0)
        if d.product_id:
            p, cost = take_product(c, sid, d.product_id, d.qty, d.variant_id)
            item = (p["id"], p["name"], d.qty)
            amount = amount or p["price"] * d.qty
            concept = concept or f"{d.qty} × {p['label']}"
        if not amount or amount <= 0:
            raise HTTPException(400, "El monto debe ser mayor a cero.")
        c.execute("UPDATE clients SET balance = balance + ? WHERE id=?", (amount, cl["id"]))
        c.execute("INSERT INTO sales(store_id,client_id,kind,concept,amount,cost,method,product_id,product_name,qty) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (sid, cl["id"], "fiado", f"Fiado: {cl['name']}" + (f" ({concept})" if concept else ""), amount, cost, "Fiado", *item))
    return {"ok": True}

@app.post("/api/clients/{cid}/pay")
def pay_fiado(cid: int, d: PayIn, u=Depends(current_user)):
    if d.method not in METHODS:
        raise HTTPException(400, "Medio de pago inválido.")
    with db.conn() as c:
        cl = c.execute("SELECT * FROM clients WHERE id=? AND store_id=?", (cid, u["store_id"])).fetchone()
        if not cl:
            raise HTTPException(404, "Cliente inexistente.")
        if d.amount <= 0 or d.amount > cl["balance"] + 0.005:
            raise HTTPException(400, "El monto debe ser mayor a cero y no superar la deuda.")
        c.execute("UPDATE clients SET balance = MAX(balance - ?, 0) WHERE id=?", (d.amount, cid))
        c.execute("INSERT INTO sales(store_id,client_id,kind,concept,amount,method,is_payment) VALUES (?,?,?,?,?,?,1)",
                  (u["store_id"], cid, "entrada", f"Cobro fiado: {cl['name']}", d.amount, d.method))
    return {"ok": True}

# ---------- Productos / inventario / catálogo ----------
def check_product(d: ProductIn):
    if not d.name.strip():
        raise HTTPException(400, "El producto necesita un nombre.")
    if d.price < 0 or d.cost < 0 or d.stock < 0 or d.min_stock < 0:
        raise HTTPException(400, "Precio, costo y stock no pueden ser negativos.")
    if d.promo_price:
        if not 0 < d.promo_price < d.price:
            raise HTTPException(400, "El precio de promo tiene que ser menor al precio normal.")
        if not re.match(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$", d.promo_end or ""):
            raise HTTPException(400, "Elegí hasta qué día y hora dura la promo.")
    if len(d.images) > 5:
        raise HTTPException(400, "Cada producto admite hasta 5 imágenes.")
    if any(not IMG_URL.match(i) and not image_store.is_ours(i) and (len(i) > 450_000 or not IMG.match(i)) for i in d.images):
        raise HTTPException(400, "Las imágenes deben ser PNG, JPG o WebP y pesar menos de 450 KB cada una.")

IMG_URL = re.compile(r"^/api/img/(\d+)/(\d+)\?v=[0-9a-f]{0,12}$")
log_img = logging.getLogger("affari.images")

def store_images(imgs, sid):
    """Fotos nuevas (data URL) -> WebP en Supabase Storage. En la base solo queda la URL pública (nunca base64 nuevo)."""
    try:
        return image_store.persist_images(imgs, f"products/{sid}")
    except image_store.ImageStoreError as e:
        log_img.warning("producto: %s", e)
        raise HTTPException(502, "No pudimos guardar las fotos. Probá de nuevo en un momento.")

# Productos ya migrados guardan una lista chica de URLs: se lee directo (el base64 viejo nunca se trae en los listados).
IMG_URLS_SQL = "CASE WHEN substr(images,1,6)='[\"http' THEN images END AS img_urls"

def product_images(r):
    """Fotos de un producto para el navegador: URL pública de Supabase tal cual (la sirve su CDN) o, si aún es base64, /api/img."""
    urls = parse_images(r["img_urls"]) if r["img_urls"] else []
    if urls:
        return [u if isinstance(u, str) and u.startswith("http") else img_url(r["id"], i, r["img_v"]) for i, u in enumerate(urls)]
    return [img_url(r["id"], i, r["img_v"]) for i in range(r["img_n"])]

_JUNK = re.compile(r"^\$(undefined|null|nan)$", re.I)
def clean_text(t):
    """Productos importados antes del arreglo pueden tener «$undefined» como categoría o descripción: no se muestra."""
    return "" if isinstance(t, str) and _JUNK.match(t.strip()) else t

def clean_product(d):
    for k in ("category", "description"):
        if k in d: d[k] = clean_text(d[k])
    return d

def img_url(pid, i, v):
    return f"/api/img/{pid}/{i}?v={v}"

def resolve_images(c, sid, pid, images):
    """El navegador devuelve las fotos que ya tenía como URL (no las reenvía en base64): se reemplazan por lo guardado. Las nuevas llegan como data URL."""
    stored = None
    out = []
    for i in images:
        m = IMG_URL.match(i)
        if not m:
            out.append(i); continue
        if pid is None or int(m.group(1)) != pid:
            continue
        if stored is None:
            r = c.execute("SELECT images FROM products WHERE id=? AND store_id=?", (pid, sid)).fetchone()
            stored = parse_images(r["images"]) if r else []
        k = int(m.group(2))
        if k < len(stored): out.append(stored[k])
    return out

def save_meta(c, pid, imgs):
    n, v = db.img_meta(imgs)
    c.execute("UPDATE products SET img_n=?, img_v=? WHERE id=?", (n, v, pid))

def _warm_now(pid, imgs):
    """Con la foto ya guardada, deja listas las miniaturas ANTES de responder: así nadie tiene que esperar (ni fallar) al pedirlas."""
    try:
        n, v = db.img_meta(imgs)
        if n: _gen_thumbs(pid, v)
    except Exception:
        _warm_later(pid, db.img_meta(imgs)[1], delay=5)      # si falla ahora, se reintenta en segundo plano

@app.get("/api/products")
def list_products(u=Depends(current_user)):
    _warm_store(u["store_id"])                      # si a algún producto le faltan miniaturas, se preparan en segundo plano
    with db.conn() as c:
        rows = c.execute(f"SELECT id,store_id,name,description,price,cost,stock,min_stock,active,category,promo_price,promo_end,combo,img_n,img_v,{IMG_URLS_SQL} FROM products WHERE store_id=? ORDER BY name COLLATE NOCASE", (u["store_id"],)).fetchall()
        out = ops.attach_variants(c, [clean_product({**{k: v for k, v in dict(r).items() if k not in ("img_n", "img_v", "img_urls")}, "active": bool(r["active"]),
                                       "images": product_images(r)}) for r in rows])
        for p in out: p["promo_on"] = ops.promo_on(p)
        ops.apply_combos(c, u["store_id"], out)
    return out

_THUMBS = {}                      # (pid, i, v, w) -> (bytes, mime); caché chica en memoria para no reescalar la misma foto cada vez
_THUMBS_MAX = 400
_THUMB_W = (160, 320, 640)
_IMG_RE = re.compile(r"^data:(image/[a-z]+);base64,(.+)$", re.S)

def _thumb(raw, mime, w):
    """Versión reducida (ancho máx. w) de la foto. Si algo falla, se devuelve la original.
    En JPEG se usa draft(): el decodificador entrega la foto ya a 1/2, 1/4 u 1/8 de tamaño, que es varias veces más rápido que abrirla entera."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        if im.width <= w: return raw, mime
        h = max(1, round(im.height * w / im.width))
        if im.format == "JPEG":
            im.draft("RGB", (w, h))
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        im = im.resize((w, h), Image.BICUBIC, reducing_gap=2.0)
        buf = io.BytesIO()
        if im.mode == "RGBA": im.save(buf, "WEBP", quality=78, method=2); return buf.getvalue(), "image/webp"
        im.save(buf, "JPEG", quality=78); return buf.getvalue(), "image/jpeg"
    except Exception:
        return raw, mime

_IMG_SLOTS = threading.Semaphore(3)           # a lo sumo 3 fotos procesándose a la vez: el resto espera y no agota las conexiones a la base
_GEN_LOCKS, _GEN_LOCKS_L = {}, threading.Lock()
_WARM_AT = {}

def _gen_one(pid, i, v, w):
    """Prepara UNA miniatura (foto i, ancho w) y la guarda. Es lo que se usa cuando alguien pide una que todavía no existe: rápido, sin tocar el resto.
    Devuelve False si el producto cambió de versión o la foto no existe."""
    with _IMG_SLOTS:
        with db.conn() as c:
            if c.execute("SELECT 1 FROM product_thumbs WHERE product_id=? AND idx=? AND w=? AND v=?", (pid, i, w, v)).fetchone():
                return True
            r = c.execute("SELECT images, img_v FROM products WHERE id=?", (pid,)).fetchone()
        if not r or v != r["img_v"]:
            return False
        imgs = parse_images(r["images"])
        m = _IMG_RE.match(imgs[i] or "") if 0 <= i < len(imgs) else None
        if not m:
            return False
        data, mime = _thumb(base64.b64decode(m.group(2)), m.group(1), w)
        try:
            with db.conn() as c:
                c.execute("DELETE FROM product_thumbs WHERE product_id=? AND idx=? AND w=?", (pid, i, w))
                c.execute("INSERT INTO product_thumbs(product_id,idx,v,w,mime,data) VALUES (?,?,?,?,?,?)", (pid, i, v, w, mime, base64.b64encode(data).decode()))
        except Exception:
            pass                                                # otro pedido la guardó justo antes: da igual
    return True

def _gen_thumbs(pid, v, first_only=False):
    """Lee las fotos del producto UNA vez y guarda sus miniaturas (160/320/640). first_only=True hace solo la foto principal (lo que se ve en las listas).
    Devuelve False si la versión ya cambió."""
    with _GEN_LOCKS_L:
        lock = _GEN_LOCKS.setdefault(pid, threading.Lock())
    with lock, _IMG_SLOTS:
        with db.conn() as c:
            if c.execute("SELECT 1 FROM product_thumbs WHERE product_id=? AND v=? LIMIT 1", (pid, v)).fetchone():
                return True                                    # otro pedido ya las generó mientras esperábamos
            r = c.execute("SELECT images, img_v FROM products WHERE id=?", (pid,)).fetchone()
        if not r or v != r["img_v"]:
            return False
        rows = []
        for i, src in enumerate(parse_images(r["images"])[:1 if first_only else 5]):
            m = _IMG_RE.match(src or "")
            if not m:
                continue
            raw = base64.b64decode(m.group(2))
            for w in _THUMB_W:
                data, mime = _thumb(raw, m.group(1), w)
                rows.append((pid, i, v, w, mime, base64.b64encode(data).decode()))
        with db.conn() as c:
            c.execute("DELETE FROM product_thumbs WHERE product_id=?", (pid,))
            for row in rows:
                c.execute("INSERT INTO product_thumbs(product_id,idx,v,w,mime,data) VALUES (?,?,?,?,?,?)", row)
    return True

def _warm_later(pid, v, delay=3):
    """Prepara las miniaturas en segundo plano (después de guardar un producto), para que el primer visitante no las espere."""
    def run():
        try: _gen_thumbs(pid, v)
        except Exception: pass
    t = threading.Timer(delay, run); t.daemon = True; t.start()

_MISSING = "SELECT p.id, p.img_v FROM products p WHERE p.img_n>0 AND substr(p.images,1,6) <> '[\"http' AND NOT EXISTS (SELECT 1 FROM product_thumbs t WHERE t.product_id=p.id AND t.v=p.img_v)"

def _warm_rows(rows):
    """Prepara la foto principal de varios productos en paralelo (3 a la vez)."""
    from concurrent.futures import ThreadPoolExecutor
    def one(r):
        try: _gen_thumbs(r["id"], r["img_v"], first_only=True)
        except Exception: pass
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, rows))

def _warm_store(sid):
    """Repone las miniaturas que falten de un comercio (se llama al abrir el panel o el catálogo). Como máximo una vez cada 2 minutos por comercio."""
    if time.time() - _WARM_AT.get(sid, 0) < 120:
        return
    _WARM_AT[sid] = time.time()
    def run():
        try:
            with db.conn() as c:
                rows = c.execute(_MISSING + " AND p.store_id=? LIMIT 400", (sid,)).fetchall()
            _warm_rows(rows)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()

def _warm_all():
    """Al arrancar el servidor: deja listas las miniaturas de TODOS los productos que no las tengan (productos viejos, cambios de versión,
    miniaturas que fallaron). Primero la foto principal de cada uno, en paralelo."""
    time.sleep(2)
    tried = set()                                            # un producto cuya foto no se pudo achicar no se reintenta en bucle
    for _ in range(100):
        try:
            with db.conn() as c:
                rows = [r for r in c.execute(_MISSING + " LIMIT 300").fetchall() if (r["id"], r["img_v"]) not in tried][:30]
            if not rows: return
            tried.update((r["id"], r["img_v"]) for r in rows)
            _warm_rows(rows)
        except Exception:
            time.sleep(3)

threading.Thread(target=_warm_all, daemon=True).start()

_IMG_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}
_IMG_SHORT = {"Cache-Control": "public, max-age=60"}            # respuestas de emergencia: no quedan guardadas para siempre
_DATA_RE = re.compile(r"^data:(image/[a-z+.-]+);base64,(.+)$", re.S)

def _current_image(pid, i):
    """(version vigente, data URL de la foto i) o (None, None) si el producto o la foto ya no existen."""
    with _IMG_SLOTS:
        with db.conn() as c:
            r = c.execute("SELECT images, img_v FROM products WHERE id=?", (pid,)).fetchone()
    imgs = parse_images(r["images"]) if r else []
    if not r or not 0 <= i < len(imgs):
        return None, None
    return r["img_v"], imgs[i]

@app.get("/api/img/{pid}/{i}")
def product_image(pid: int, i: int, v: str = "", w: int = 0):
    """Foto de producto como archivo cacheable. La URL lleva la versión, así que el navegador la baja una sola vez.
    w=160/320/640 pide una versión reducida (se guarda en product_thumbs al guardar el producto).
    Regla de oro: si la foto existe, SIEMPRE se responde una imagen: si la versión pedida quedó vieja se redirige a la vigente,
    y si la miniatura no se pudo preparar se achica al vuelo o se entrega la original."""
    key = (pid, i, v, w)
    thumb = w in _THUMB_W
    hit = _THUMBS.get(key) if thumb else None
    if hit:
        return Response(hit[0], media_type=hit[1], headers=_IMG_HEADERS)
    if thumb:
        def lookup():
            with db.conn() as c:
                return c.execute("SELECT mime, data FROM product_thumbs WHERE product_id=? AND idx=? AND w=? AND v=?", (pid, i, w, v)).fetchone()
        try:
            r = lookup()
            if not r and _gen_one(pid, i, v, w):
                r = lookup()
        except Exception:
            r = None
        if r:
            hit = (base64.b64decode(r["data"]), r["mime"])
            if len(_THUMBS) >= _THUMBS_MAX: _THUMBS.pop(next(iter(_THUMBS)), None)
            _THUMBS[key] = hit
            return Response(hit[0], media_type=hit[1], headers=_IMG_HEADERS)
    cur_v, src = _current_image(pid, i)
    if src is None:
        raise HTTPException(404, "Imagen inexistente.")
    if image_store.is_ours(src):                             # ya está en Supabase Storage (listas viejas del navegador): se manda a su CDN
        return RedirectResponse(src, status_code=302, headers={"Cache-Control": "public, max-age=86400"})
    if v != cur_v:                                           # la lista del navegador quedó vieja: se lo manda a la versión actual
        return RedirectResponse(f"/api/img/{pid}/{i}?v={cur_v}" + (f"&w={w}" if thumb else ""), status_code=307, headers={"Cache-Control": "no-store"})
    m = _DATA_RE.match(src)
    if not m:
        raise HTTPException(404, "Imagen inexistente.")
    raw, mime = base64.b64decode(m.group(2)), m.group(1)
    if thumb:                                                # la miniatura no estaba: se achica al vuelo (o va la original si falla)
        data, mime2 = _thumb(raw, mime, w)
        return Response(data, media_type=mime2, headers=_IMG_SHORT)
    return Response(raw, media_type=mime, headers=_IMG_HEADERS)

@app.get("/api/thumbs")
def thumbs_batch(k: str = ""):
    """Miniaturas (160 px) de la foto principal de muchos productos en UN solo pedido: k = "id:versión,id:versión,…" (máx. 60).
    Devuelve {"id:versión": "data:image/…;base64,…"}. Es mucho más rápido que 150 pedidos sueltos; y como la clave incluye la versión,
    cuando viene completa el navegador la guarda para siempre."""
    pairs = []
    for part in k.split(",")[:60]:
        m = re.fullmatch(r"(\d+):([0-9a-f]{0,12})", part)
        if m: pairs.append((int(m[1]), m[2]))
    out = {}
    def fetch():
        with db.conn() as c:
            rows = c.execute(f"SELECT product_id, v, mime, data FROM product_thumbs WHERE idx=0 AND w=160 AND product_id IN ({','.join('?' * len(pairs))})",
                             tuple(p for p, _ in pairs)).fetchall()
        for r in rows:
            if (r["product_id"], r["v"]) in want:
                out[f"{r['product_id']}:{r['v']}"] = f"data:{r['mime']};base64,{r['data']}"
    if pairs:
        want = set(pairs)
        fetch()
        falta = [(p, v) for p, v in pairs if f"{p}:{v}" not in out]
        for p, v in falta[:15]:                                # las que aún no estaban se preparan ahora (una foto, un ancho: es rápido)
            try:
                if _gen_one(p, 0, v, 160): fetch()
            except Exception:
                pass
    done = all(f"{p}:{v}" in out for p, v in pairs)
    return JSONResponse(out, headers=_IMG_HEADERS if done else {"Cache-Control": "no-store"})

@app.post("/api/products")
def create_product(d: ProductIn, u=Depends(current_user)):
    check_product(d)
    imgs = store_images([i for i in d.images if not IMG_URL.match(i)], u["store_id"])
    with db.conn() as c:
        billing.check_product_limit(c, u)         # plan gratis: hasta 50 productos
        pid = c.execute("INSERT INTO products(store_id,name,description,price,cost,stock,min_stock,active,category,images) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (u["store_id"], d.name.strip(), d.description.strip(), d.price, d.cost, d.stock, d.min_stock, int(d.active), d.category.strip()[:40], json.dumps(imgs))).lastrowid
        save_meta(c, pid, imgs)
        c.execute("UPDATE products SET promo_price=?, promo_end=? WHERE id=?", (d.promo_price or 0, d.promo_end or "", pid))
    _warm_now(pid, imgs)
    return {"id": pid}

@app.post("/api/products/combo")
def create_combo(d: ComboIn, u=Depends(current_user)):
    ids, sid, name = list(dict.fromkeys(d.ids)), u["store_id"], d.name.strip()[:120]
    if not 2 <= len(ids) <= 20 or not name or d.price <= 0:
        raise HTTPException(400, "Un combo necesita 2 productos o más, un nombre y un precio.")
    with db.conn() as c:
        billing.check_product_limit(c, u)
        rows = [c.execute("SELECT id,name,cost,images,combo FROM products WHERE id=? AND store_id=?", (i, sid)).fetchone() for i in ids]
        if not all(rows) or any(r["combo"] or ops.has_variants(c, r["id"]) for r in rows):
            raise HTTPException(400, "No se pueden combinar combos ni productos con variantes.")
        imgs = [x[0] for x in (parse_images(r["images"]) for r in rows) if x][:5]
        pid = c.execute("INSERT INTO products(store_id,name,description,price,cost,stock,min_stock,active,category,images,combo) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (sid, name, "Incluye: " + ", ".join(r["name"] for r in rows), d.price, sum(r["cost"] for r in rows), 0, 0, 1, "Combos", json.dumps(imgs), json.dumps(ids))).lastrowid
        save_meta(c, pid, imgs)
    _warm_now(pid, imgs)
    return {"id": pid}

@app.put("/api/products/{pid}")
def update_product(pid: int, d: ProductIn, u=Depends(current_user)):
    check_product(d)
    with db.conn() as c:
        imgs = resolve_images(c, u["store_id"], pid, d.images)
    imgs = store_images(imgs, u["store_id"])           # sube las nuevas (y las viejas en base64, si quedaban) fuera de la transacción
    with db.conn() as c:
        n = c.execute("UPDATE products SET name=?,description=?,price=?,cost=?,stock=?,min_stock=?,active=?,category=?,images=? WHERE id=? AND store_id=?",
                      (d.name.strip(), d.description.strip(), d.price, d.cost, d.stock, d.min_stock, int(d.active), d.category.strip()[:40], json.dumps(imgs), pid, u["store_id"])).rowcount
        if n:
            save_meta(c, pid, imgs)
            if d.promo_price is not None:
                c.execute("UPDATE products SET promo_price=?, promo_end=? WHERE id=?", (d.promo_price, d.promo_end or "", pid))
            ops.sync_variant_stock(c, pid)     # con variantes, el stock total es la suma de ellas
    if not n:
        raise HTTPException(404, "Producto inexistente.")
    _warm_now(pid, imgs)
    return {"ok": True}

# ---------- Ver y recortar fotos (lo usa el conector MCP) ----------
class CropIn(BaseModel):
    x: float; y: float; width: float; height: float      # en % de la foto, desde arriba a la izquierda

def _open_photo(c, sid, pid, n):
    """(texto guardado, lista de fotos, imagen PIL) de la foto n (desde 1) de un producto del negocio."""
    r = c.execute("SELECT images FROM products WHERE id=? AND store_id=?", (pid, sid)).fetchone()
    imgs = parse_images(r["images"]) if r else []
    if not 1 <= n <= len(imgs):
        raise HTTPException(404, f"Ese producto no tiene la foto {n} (tiene {len(imgs)}).")
    try:
        src = imgs[n - 1]
        if image_store.is_ours(src):
            src = image_store.fetch_data_url(src)
        im = Image.open(io.BytesIO(image_store.decode_data_url(src)))
        im = ImageOps.exif_transpose(im).convert("RGBA")
    except Exception as e:
        log_img.warning("recorte: %s", e)
        raise HTTPException(502, "No pudimos abrir esa foto.")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im, mask=im.getchannel("A"))
    return r["images"], imgs, flat

def _jpeg_url(im):
    im.thumbnail((800, 800))                              # igual que el recortador de la app
    for q in (85, 72, 60, 50):
        out = io.BytesIO(); im.save(out, "JPEG", quality=q)
        url = "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
        if len(url) < 420_000:
            break
    return url

@app.get("/api/products/{pid}/photos/{n}")
def view_photo(pid: int, n: int, u=Depends(current_user)):
    with db.conn() as c:
        _, imgs, im = _open_photo(c, u["store_id"], pid, n)
    url = _jpeg_url(im)
    return {"image": url, "width": im.width, "height": im.height, "total": len(imgs)}

@app.post("/api/products/{pid}/photos/{n}/crop")
def crop_photo(pid: int, n: int, d: CropIn, u=Depends(current_user)):
    if not (d.x >= 0 and d.y >= 0 and d.width >= 5 and d.height >= 5 and d.x + d.width <= 100.01 and d.y + d.height <= 100.01):
        raise HTTPException(400, "Recorte fuera de la foto: usá porcentajes de 0 a 100 (mínimo 5 de ancho y alto).")
    with db.conn() as c:
        old, imgs, im = _open_photo(c, u["store_id"], pid, n)
    w, h = im.size
    im = im.crop((round(w * d.x / 100), round(h * d.y / 100), round(w * (d.x + d.width) / 100), round(h * (d.y + d.height) / 100)))
    imgs[n - 1] = _jpeg_url(im)
    imgs = store_images(imgs, u["store_id"])
    with db.conn() as c:
        if not c.execute("UPDATE products SET images=? WHERE id=? AND store_id=? AND images=?", (json.dumps(imgs), pid, u["store_id"], old)).rowcount:
            raise HTTPException(409, "Las fotos cambiaron mientras recortaba. Probá de nuevo.")
        save_meta(c, pid, imgs)
    _warm_now(pid, imgs)
    return {"ok": True, "width": im.width, "height": im.height}

@app.delete("/api/products/{pid}")
def delete_product(pid: int, u=Depends(current_user)):
    with db.conn() as c:
        c.execute("DELETE FROM products WHERE id=? AND store_id=?", (pid, u["store_id"]))
    return {"ok": True}

@app.post("/api/products/{pid}/stock")
def add_stock(pid: int, d: StockIn, u=Depends(current_user)):
    if d.qty < 1:
        raise HTTPException(400, "Ingresá una cantidad mayor a cero.")
    with db.conn() as c:
        if ops.has_variants(c, pid):
            raise HTTPException(400, "Este producto tiene variantes: ingresá el stock en cada variante.")
        n = c.execute("UPDATE products SET stock = stock + ? WHERE id=? AND store_id=?", (d.qty, pid, u["store_id"])).rowcount
        row = c.execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()
    if not n:
        raise HTTPException(404, "Producto inexistente.")
    return {"stock": row["stock"]}

# ---------- Estadísticas y reportes ----------
def _report(u, date_from, date_to):
    try:
        d1, d2 = reports.parse_range(date_from, date_to)
    except ValueError as e:
        raise HTTPException(400, str(e))
    with db.conn() as c:
        return reports.build(c, u["store_id"], d1, d2)

@app.get("/api/reports")
def report_json(date_from: Optional[str] = Query(None, alias="from"), date_to: Optional[str] = Query(None, alias="to"), u=Depends(current_user)):
    return _report(u, date_from, date_to)

@app.get("/api/reports/export.{fmt}")
def report_export(fmt: str, date_from: Optional[str] = Query(None, alias="from"), date_to: Optional[str] = Query(None, alias="to"), u=Depends(current_user)):
    if fmt not in ("xlsx", "pdf"):
        raise HTTPException(404, "Formato no disponible.")
    r = _report(u, date_from, date_to)
    data, mime = (exporters.to_xlsx(r, u["business"]), exporters.XLSX_MIME) if fmt == "xlsx" else (exporters.to_pdf(r, u["business"]), "application/pdf")
    name = f'affari-balance-{r["period"]["from"]}_{r["period"]["to"]}.{fmt}'
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})

# ---------- Catálogo público (sin login) ----------
def find_catalog(c, slug):
    s = c.execute("""SELECT k.id, k.store_id, k.name, k.type, k.theme, k.logo, s.hours, u.phone
                       FROM catalogs k JOIN stores s ON s.id = k.store_id JOIN users u ON u.id = s.user_id WHERE k.slug=?""", (slug,)).fetchone()
    if not s:
        raise HTTPException(404, "Este catálogo no existe.")
    return s

@app.get("/api/public/{slug}")
def public_catalog(slug: str):
    with db.conn() as c:
        s = find_catalog(c, slug)
        sid = s["store_id"]
        ob = billing.owner_access(c, sid)
        rank = c.execute("SELECT COUNT(*) FROM catalogs WHERE store_id=? AND id<=?", (sid, s["id"])).fetchone()[0]
        if not ob or not billing.allows(ob, "catalog") or rank > ob["catalog_limit"]:
            raise HTTPException(404, "Este catálogo no está disponible por ahora.")      # plan gratis o fuera del cupo: se apaga
        prods = c.execute(f"SELECT id,name,description,price,stock,category,promo_price,promo_end,combo,img_n,img_v,{IMG_URLS_SQL} FROM products WHERE store_id=? AND active=1 ORDER BY name COLLATE NOCASE", (sid,)).fetchall()
        prods = ops.apply_combos(c, sid, [dict(p) for p in prods])
        rated = {r[0]: (r[1], r[2]) for r in c.execute("SELECT r.product_id, AVG(r.stars), COUNT(*) FROM reviews r JOIN products p ON p.id=r.product_id WHERE p.store_id=? GROUP BY r.product_id", (sid,)).fetchall()}
        for p in prods:
            p["rating"], p["reviews"] = rated.get(p["id"], (0, 0))
    _warm_store(sid)
    return {"server_now": int(time.time() * 1000),        # hora del servidor: el navegador corrige un reloj mal puesto al calcular «Abierto ahora»
            "store": {"name": s["name"], "type": s["type"], "phone": s["phone"], "logo": s["logo"], "hours": hrs.parse_hours(s["hours"]), "theme": theme_view(parse_theme(s["theme"]), s["id"])},
            "products": [clean_product({**{k: v for k, v in dict(p).items() if k not in ("img_n", "img_v", "img_urls")}, "images": product_images(p)}) for p in prods]}

@app.get("/api/media/{sid}/{key}")
def store_media(sid: int, key: str, v: str = ""):
    """Fondo, portada o banner del catálogo como archivo (la URL lleva la versión: el navegador lo guarda 1 año)."""
    with db.conn() as c:
        r = c.execute("SELECT theme FROM catalogs WHERE id=?", (sid,)).fetchone()
    th = parse_theme(r["theme"]) if r else {}
    if key in MEDIA_KEYS:
        data = th.get(key)
    else:
        m = re.match(r"^p(\d)$", key)
        ps = th.get("promos") or []
        data = ps[int(m.group(1))] if m and int(m.group(1)) < len(ps) else None
    if image_store.is_ours(data):                            # banner/portada/fondo ya en Supabase Storage (cliente con versión vieja)
        return RedirectResponse(data, status_code=302, headers={"Cache-Control": "public, max-age=86400"})
    m = re.match(r"^data:(image/[a-z]+);base64,(.+)$", data or "", re.S)
    if not m:
        raise HTTPException(404, "Imagen inexistente.")
    return Response(base64.b64decode(m.group(2)), media_type=m.group(1), headers={"Cache-Control": "public, max-age=31536000, immutable"})

@app.get("/api/public/{slug}/qr.svg")
def public_qr(slug: str, request: Request):
    import segno
    with db.conn() as c:
        find_catalog(c, slug)
    buf = io.BytesIO()
    segno.make(f"{str(request.base_url).rstrip('/')}/c/{slug}", error="m").save(buf, kind="svg", scale=8, border=2, dark="#0F172A", xmldecl=False)
    return Response(buf.getvalue(), media_type="image/svg+xml")

import notifications
app.include_router(notifications.make_router(current_user))   # campanita de avisos
import product_reviews
app.include_router(product_reviews.make_router(current_user))   # estrellas y comentarios
app.include_router(google_auth.make_router(load_user, public_user))   # inicio de sesión con Google + /api/config
app.include_router(ops.make_router(current_user))     # parte 5: variantes, proveedores, deudas, caja, comprobantes
app.include_router(balance.make_router(current_user))   # Balance mensual (ingresos, egresos, ganancia, medios de pago)
app.include_router(quotes.make_router(current_user))    # Presupuestos
app.include_router(receipts.make_router(current_user))  # Historial de comprobantes y marca de enviado
app.include_router(movements.make_router(current_user))  # corregir entradas y salidas: editar, anular y restaurar
app.include_router(billing.make_router(current_user, forget_user, db))   # planes, checkout y webhook de Mercado Pago
import mcp_server
app.include_router(mcp_server.make_router(app, current_user))   # MCP para Claude y ChatGPT
app.include_router(ai_agent.make_router(current_user))  # descripciones de producto con IA
import chatbot
app.include_router(chatbot.make_router(current_user))   # asistente multi-proveedor
app.include_router(cf_images.make_router(current_user))  # fotos de producto con IA (Cloudflare Workers AI)
app.include_router(treinta_import.make_router(current_user))  # importar catálogo desde Treinta

# Archivos estáticos: solo carpetas públicas (nunca la raíz, para no exponer backend/ ni .env)
for folder in ("css", "js", "assets"):
    app.mount(f"/{folder}", StaticFiles(directory=os.path.join(ROOT, folder)), name=folder)

@app.get("/c/{slug}")
def catalog_page(slug: str):
    return FileResponse(os.path.join(ROOT, "catalog.html"))

# PWA: el Service Worker debe servirse desde la raíz para controlar todo el sitio (scope "/")
@app.api_route("/ping", methods=["GET", "HEAD"], include_in_schema=False)
def ping():
    """Health check / keep-alive: no toca la base de datos, responde al instante."""
    return {"status": "ok", "message": "Affari is awake"}

@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(os.path.join(ROOT, "sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

@app.get("/manifest.json", include_in_schema=False)
def web_manifest():
    return FileResponse(os.path.join(ROOT, "manifest.json"), media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})

@app.get("/")
def index():
    return FileResponse(os.path.join(ROOT, "index.html"))

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    # Desarrollo local: python app.py (reload solo si DEV=1). En Render se usa gunicorn (ver Procfile / render.yaml).
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=os.getenv("DEV") == "1")
