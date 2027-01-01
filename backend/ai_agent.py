"""Asistente IA de Affari (Pollinations.ai con function calling).

El modelo NO toca la base de datos directamente: solo puede pedir estas herramientas, que se ejecutan acá,
siempre limitadas al negocio (store_id) del usuario autenticado:
  search_products · create_product · update_product · adjust_stock · get_low_stock · sales_summary · list_debtors
Acepta fotos (se las ve el modelo y, si corresponde, se guardan como imágenes del producto).
"""
import base64, io, json, logging, re, threading, time
from collections import defaultdict, deque
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import database as db
import operations as ops
import reports
import image_store
import ai_keys as gk

log = logging.getLogger("affari.ai")
IMG = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$")
MAX_STEPS, HISTORY_TURNS, MAX_IMAGES = 6, 14, 5
ars = lambda n: "$" + f"{float(n or 0):,.0f}".replace(",", ".")


S, N, I, B = ({"type": t} for t in ("STRING", "NUMBER", "INTEGER", "BOOLEAN"))


# ---------------------------------------------------------------- herramientas
class ToolError(Exception):
    pass

def _int(v, name, lo=0, hi=10_000_000):
    try:
        if isinstance(v, bool): raise ValueError
        n = int(float(v))
    except (TypeError, ValueError):
        raise ToolError(f"{name} debe ser un número entero.")
    if n < lo or n > hi:
        raise ToolError(f"{name} fuera de rango.")
    return n

def _num(v, name):
    try:
        if isinstance(v, bool): raise ValueError
        n = float(v)
    except (TypeError, ValueError):
        raise ToolError(f"{name} debe ser un número.")
    if n < 0 or n > 1e12:
        raise ToolError(f"{name} fuera de rango.")
    return round(n, 2)

def _for_model(img):
    """Copia liviana (máx. 768 px) de la foto solo para que la mire el modelo: menos datos al modelo = respuesta más rápida. Lo que se guarda es la original."""
    try:
        from PIL import Image
        b64 = img.split(";base64,", 1)[1]
        im = Image.open(io.BytesIO(base64.b64decode(b64)))
        if max(im.size) <= 768:
            return img
        im = im.convert("RGB"); im.thumbnail((768, 768))
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=72)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return img

def _store(images, sid):
    """Fotos adjuntas en el chat (data URL) -> WebP en Supabase Storage; en la base queda solo la URL."""
    try:
        return image_store.persist_images(images, f"products/{sid}")
    except image_store.ImageStoreError:
        raise ToolError("No pude guardar las fotos en este momento. Probá de nuevo en un rato.")

def _pick(imgs, idxs):
    out = []
    for i in idxs or []:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(imgs) and imgs[i] not in out:
            out.append(imgs[i])
    return out[:MAX_IMAGES]


def t_create_product(c, sid, a, imgs):
    name = str(a.get("name") or "").strip()[:120]
    if not name:
        raise ToolError("Falta el nombre del producto.")
    dup = c.execute("SELECT id, stock FROM products WHERE store_id=? AND lower(name)=?", (sid, name.lower())).fetchone()
    if dup:
        raise ToolError(f"Ya existe «{name}» (id {dup['id']}, stock {dup['stock']}). Usá adjust_stock o update_product en vez de crearlo de nuevo.")
    price = _num(a["price"], "price") if a.get("price") is not None else 0
    cost = _num(a["cost"], "cost") if a.get("cost") is not None else 0
    stock = _int(a.get("stock", 0), "stock")
    min_stock = _int(a["min_stock"], "min_stock") if a.get("min_stock") is not None else 5
    images = _store(_pick(imgs, a.get("image_indexes")), sid)
    active = price > 0                                   # sin precio no se publica en el catálogo
    pid = c.execute("INSERT INTO products(store_id,name,description,price,cost,stock,min_stock,active,category,images) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (sid, name, str(a.get("description") or "").strip()[:600], price, cost, stock, min_stock, int(active),
                     str(a.get("category") or "").strip()[:40], json.dumps(images))).lastrowid
    n_img, v_img = db.img_meta(images)
    c.execute("UPDATE products SET img_n=?, img_v=? WHERE id=?", (n_img, v_img, pid))
    nv = 0
    for v in (a.get("variants") or [])[:30]:
        vname = str(v.get("name") or "").strip()[:60]
        if not vname:
            continue
        c.execute("INSERT INTO product_variants(product_id,name,sku,price,cost,stock,min_stock) VALUES (?,?,?,?,?,?,?)",
                  (pid, vname, "", _num(v["price"], "price") if v.get("price") is not None else 0, 0, _int(v.get("stock", 0), "stock"), 2)); nv += 1
    ops.sync_variant_stock(c, pid)
    total = c.execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()[0]
    res = {"ok": True, "id": pid, "name": name, "stock": total, "price": price, "published_in_catalog": active, "images_saved": len(images), "variants_created": nv}
    if not active:
        res["note"] = "Sin precio: quedó inactivo en el catálogo hasta que se le cargue uno."
    return res, {"ok": True, "text": f"Producto creado: {name} · {total} u." + (f" · {ars(price)}" if price else " · sin precio") + (f" · {len(images)} foto(s)" if images else "")}


HANDLERS = {"create_product": t_create_product}

def run_tool(sid, name, args, imgs):
    """Ejecuta una herramienta en su propia transacción. Devuelve (resultado_para_el_modelo, chip_para_la_UI)."""
    fn = HANDLERS.get(name)
    if not fn:
        return {"error": f"Herramienta desconocida: {name}"}, None
    try:
        with db.conn() as c:
            return fn(c, sid, args if isinstance(args, dict) else {}, imgs)
    except ToolError as e:
        return {"error": str(e)}, {"ok": False, "text": str(e)} if name in ("create_product", "update_product", "adjust_stock") else None
    except HTTPException as e:
        return {"error": str(e.detail)}, None
    except Exception:
        log.exception("Falló la herramienta %s", name)
        return {"error": "Error interno al ejecutar la acción."}, {"ok": False, "text": "No pude completar una acción."}

# ---------------------------------------------------------------- conversación
def own_keys(c, sid):
    return [r["api_key"] for r in c.execute("SELECT api_key FROM ai_keys WHERE store_id=? ORDER BY id", (sid,))]


# ---------------------------------------------------------------- descripciones automáticas (lápiz celeste)
DESC_SYSTEM = """Sos redactor de fichas de producto para el catálogo online de «{business}» ({btype}), un comercio de Argentina.
Escribís en español rioplatense, con tono cálido y comercial.
Tarea: con el nombre del producto (y la foto, si hay) escribí una descripción de 1 a 3 frases, de 280 caracteres como máximo.
Reglas: describí solo lo que se ve en la foto o se deduce del nombre (tipo de producto, color, material visible, uso). NUNCA inventes medidas, marcas, ingredientes, composición, precios ni promesas.
Sin emojis, sin comillas, sin títulos ni listas. Respondé únicamente con el texto de la descripción."""
IMG_LOCAL = re.compile(r"^/api/img/(\d+)/(\d+)\?v=[0-9a-f]{0,12}$")

def _clean_desc(text):
    t = re.sub(r"\s+", " ", text or "").strip().strip("\"'«»“”").strip()
    if len(t) > 300:
        cut = t[:300]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[:end + 1] if end > 120 else cut.rstrip() + "…"
    return t

def describe_product(u, name, category, image, keys):
    """Pide a la IA una descripción comercial a partir del nombre y (opcional) una foto data URL."""
    system = DESC_SYSTEM.format(business=u["business"], btype=u["business_type"])
    parts = [{"text": f"Producto: {name}" + (f"\nCategoría: {category}" if category else "")}]
    if image:
        mime, b64 = _for_model(image)[5:].split(";base64,", 1)
        parts.append({"inlineData": {"mimeType": mime, "data": b64}})
    res, _src = gk.generate([{"role": "user", "parts": parts}], system, None, keys, {"maxOutputTokens": 600})
    cand = (res.get("candidates") or [{}])[0]
    text = _clean_desc("".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [] if not p.get("thought")))
    if not text:
        raise HTTPException(502, "La IA no pudo describir este producto. Probá de nuevo o escribila a mano.")
    return text

# ---------------------------------------------------------------- API

class DescribeIn(BaseModel):
    name: str = ""; category: str = ""; image: str = ""
    product_id: Optional[int] = None
    save_if_empty: bool = False      # guarda la descripción en el producto, solo si todavía no tiene una


_hits, _hits_lock = defaultdict(deque), threading.Lock()
def rate_ok(sid, limit=30, window=600):
    now = time.time()
    with _hits_lock:
        q = _hits[sid]
        while q and q[0] < now - window: q.popleft()
        if len(q) >= limit: return False
        q.append(now); return True

def make_router(current_user):
    R = APIRouter(prefix="/api/ai")


    @R.post("/describe")
    def describe(d: DescribeIn, u=Depends(current_user)):
        sid, name, cat, image = u["store_id"], d.name.strip()[:120], d.category.strip()[:40], d.image.strip()
        stored = []
        if d.product_id is not None:
            with db.conn() as c:
                r = c.execute("SELECT name,category,images FROM products WHERE id=? AND store_id=?", (d.product_id, sid)).fetchone()
            if not r:
                raise HTTPException(404, "Producto inexistente.")
            name, cat = name or r["name"], cat or r["category"] or ""
            try: stored = json.loads(r["images"] or "[]")
            except ValueError: stored = []
            if not image and stored:
                image = stored[0]
        m = IMG_LOCAL.match(image)                       # foto que el formulario ya tenía guardada: se toma de la base
        if m:
            image = stored[int(m.group(2))] if d.product_id is not None and int(m.group(1)) == d.product_id and int(m.group(2)) < len(stored) else ""
        if image and image_store.is_ours(image):         # foto en Supabase Storage: se baja para dársela a la IA
            try: image = image_store.fetch_data_url(image)
            except image_store.ImageStoreError: image = ""
        if image and (len(image) > 600_000 or not IMG.match(image)):
            image = ""                                   # foto inválida o muy pesada: se describe solo por el nombre
        if not name:
            raise HTTPException(400, "Escribí primero el nombre del producto.")
        if not rate_ok(("describe", sid), limit=80, window=600):
            raise HTTPException(429, "Vas muy rápido: esperá unos minutos antes de generar más descripciones.")
        with db.conn() as c:
            keys = own_keys(c, sid)
        try:
            text = describe_product(u, name, cat, image, keys)
        except gk.AllKeysExhausted:
            raise HTTPException(429, "Se agotó la cuota de IA. Agregá tu propia clave de Pollinations en Asistente IA → Claves de IA.")
        except gk.AIError as e:
            log.warning("IA (describe): %s %s", e.kind, e)
            if e.kind == "quota":
                raise HTTPException(429, "Se agotó la cuota de IA por ahora. Probá en unos minutos o agregá tu clave en Asistente IA.")
            raise HTTPException(502, f"El servicio de IA no respondió ({e.kind}: {str(e)[:140]}). Probá de nuevo en un momento.")
        saved = False
        if d.save_if_empty and d.product_id is not None:
            with db.conn() as c:
                saved = c.execute("UPDATE products SET description=? WHERE id=? AND store_id=? AND trim(coalesce(description,''))=''",
                                  (text, d.product_id, sid)).rowcount > 0
        return {"description": text, "saved": saved}


    return R
