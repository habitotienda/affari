"""Pedidos de diseño del chat: el modelo arma los datos y la placa se abre en el Estudio de Diseño."""
import json, re
import database as db

WANTS = re.compile(r"\b(disena\w*|diseno)\b|\b(crea|creame|crear|hace|haceme|hacer|arma|armame|armar|genera|generame)\b.*\b(post|historia|placa|flyer|cartel|banner|portada)\b")
SYSTEM = ('Preparás una placa publicitaria. Respondé SOLO JSON: {{"title":"","format":"post","product":"","text":""}}. '
          'format: post, historia, banner o cartel. product: el nombre EXACTO de la lista si es sobre un producto, si no "". '
          'title: 2 a 5 palabras. text: una frase corta, sin inventar precios ni datos.\nProductos: {products}')

def wants(q):
    return not re.match(r"(como|que|donde|cuando|por que)\b", q) and bool(WANTS.search(q))

def product_names(store_id):
    with db.conn() as c:
        return [r["name"] for r in c.execute("SELECT name FROM products WHERE store_id=? ORDER BY id DESC LIMIT 40", (store_id,)).fetchall()]

def from_reply(reply):
    try:
        d = json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
        design = {k: str(d.get(k) or "").strip()[:120] for k in ("title", "format", "product", "text")}
    except (ValueError, AttributeError):
        return "No entendí el diseño. Probá así: «Diseñá una historia para mi remera».", []
    return f"Preparé la placa «{design['title'] or 'Oferta'}». Abrila para editarla y descargarla.", [{"ok": True, "text": "Abrir en el Estudio", "studio": design}]
