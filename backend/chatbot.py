"""Chatbot multi-proveedor: claves (KEYS y BYOK), catálogo de modelos, límites, caché y alta de productos."""
import base64, hashlib, json, os, re, time, unicodedata
from datetime import datetime, timedelta, timezone
import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from cryptography.fernet import Fernet, InvalidToken
import database as db, billing, ai_agent, canva
from chat_config import *

PREFIXES = [("sk-or-", "openrouter"), ("sk-ant-", "anthropic"), ("gsk_", "groq"), ("AIza", "google"), ("AQ.", "google"), ("csk-", "cerebras"),
            ("xai-", "xai"), ("nvapi-", "nvidia"), ("hf_", "huggingface"), ("fw_", "fireworks"), ("sk-", "openai")]
# nombre y URL. Las claves sin prefijo propio (Mistral, DeepSeek, Together) se indican como "proveedor|clave"
PROVIDERS = {"google": ("Google AI Studio", "https://generativelanguage.googleapis.com/v1beta"), "groq": ("Groq", "https://api.groq.com/openai/v1"),
             "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1"), "anthropic": ("Anthropic", "https://api.anthropic.com/v1"),
             "openai": ("OpenAI", os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")), "cerebras": ("Cerebras", "https://api.cerebras.ai/v1"),
             "xai": ("xAI (Grok)", "https://api.x.ai/v1"), "nvidia": ("NVIDIA", "https://integrate.api.nvidia.com/v1"),
             "huggingface": ("Hugging Face", "https://router.huggingface.co/v1"), "fireworks": ("Fireworks", "https://api.fireworks.ai/inference/v1"),
             "mistral": ("Mistral", "https://api.mistral.ai/v1"), "deepseek": ("DeepSeek", "https://api.deepseek.com"), "together": ("Together", "https://api.together.xyz/v1")}
NAMES = {k: v[0] for k, v in PROVIDERS.items()}
BASE = {k: v[1] for k, v in PROVIDERS.items()}

def clean(key):
    """Quita espacios, comillas y el «NOMBRE=» que suele venir al copiar y pegar."""
    return re.sub(r"^(export\s+)?[A-Z_]*API_KEY\s*=\s*", "", (key or "").strip()).strip("\"' \t\r\n")

def detect(key):
    if "|" in (key or ""):
        prov = key.split("|", 1)[0]
        return prov if prov in PROVIDERS else None
    return next((p for pre, p in PREFIXES if (key or "").startswith(pre)), None)

def system_keys():
    return [(k, detect(k)) for k in map(clean, re.split(r"[\s,]+", os.getenv("KEYS", ""))) if detect(k)]

def _fernet():
    secret = os.getenv("BYOK_SECRET") or os.getenv("JWT_SECRET") or ""
    if not secret:
        raise HTTPException(503, "Falta configurar BYOK_SECRET en el servidor para guardar claves.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))

def _headers(key, prov):
    key = key.split("|", 1)[-1]
    if prov == "google":                # las claves AQ. solo se aceptan en esta cabecera
        return {"x-goog-api-key": key}
    return {"x-api-key": key, "anthropic-version": "2023-06-01"} if prov == "anthropic" else {"Authorization": "Bearer " + key}

_models = {}
def _version(name):
    n = re.search(r"(?:gemini|gemma)-(\d+(?:\.\d+)?)", name)
    return float(n.group(1)) if n else 0

def models(key, prov):
    hit = _models.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    r = requests.get(BASE[prov] + "/models" + ("?pageSize=1000" if prov == "google" else ""), headers=_headers(key, prov), timeout=12)
    r.raise_for_status()
    out = []
    d = r.json()
    for m in d if isinstance(d, list) else d.get("models" if prov == "google" else "data", []):
        if prov == "google" and "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        mid = (m.get("id") or m["name"]).removeprefix("models/")
        if re.search(r"whisper|tts|embed|guard|image|audio|dall|moderation|realtime|transcri|veo|imagen|sora|rerank|live|computer|robotics|research|lyria|banana|aqa", mid, re.I):
            continue
        price = m.get("pricing") or {}
        if prov == "openrouter":
            paid = any(float(price.get(k) or 0) != 0 for k in ("prompt", "completion"))
        else:
            paid = bool(re.search(r"-pro\b", mid)) if prov == "google" else prov not in ("groq", "cerebras")
        light = re.search(r"lite|mini\b|nano|instant|haiku|gemma|\b8b", mid, re.I)
        out.append({"id": f"{prov}:{mid}", "model": mid, "provider": prov, "isPaid": paid, "tier": "light" if light else "premium" if paid else "standard"})
    out.sort(key=lambda m: (["light", "standard", "premium"].index(m["tier"]), m["isPaid"], "gemma" in m["model"], -_version(m["model"]), m["model"]))   # primero los más nuevos
    _models[key] = (time.time() + 3600, out)
    return out

def call(key, prov, model, system, msgs, max_out, images=()):
    """Devuelve (texto, tokens). Lanza excepción si hay que probar otra opción."""
    msgs = [dict(m) for m in msgs]
    if images:
        parts = [{"type": "text", "text": msgs[-1]["content"]}]
        for img in images if prov != "google" else ():
            mime, data = img[5:].split(";base64,", 1)
            parts.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}} if prov == "anthropic"
                         else {"type": "image_url", "image_url": {"url": img}})
        msgs[-1]["content"] = parts
    if prov == "google":
        contents = [{"role": "model" if m["role"] == "assistant" else "user",
                     "parts": [{"text": m["content"] if isinstance(m["content"], str) else m["content"][0]["text"]}]} for m in msgs]
        contents[-1]["parts"] += [{"inlineData": {"mimeType": i[5:].split(";base64,")[0], "data": i.split(";base64,")[1]}} for i in images]
        url, body = f"/models/{model}:generateContent", {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                                                         "generationConfig": {"maxOutputTokens": max_out + 600}}   # margen: el modelo razona antes de responder
    elif prov == "anthropic":
        url, body = "/messages", {"model": model, "system": system, "messages": msgs, "max_tokens": max_out}
    else:
        url, body = "/chat/completions", {"model": model, "messages": [{"role": "system", "content": system}] + msgs,
                                          ("max_completion_tokens" if prov == "openai" else "max_tokens"): max_out}
    r = requests.post(BASE[prov] + url, json=body, headers=_headers(key, prov), timeout=45)
    r.raise_for_status()
    d = r.json()
    u = d.get("usage") or {}
    if prov == "google":
        parts = d["candidates"][0].get("content", {}).get("parts", [])
        text, used = "".join(p.get("text", "") for p in parts if not p.get("thought")), d.get("usageMetadata", {}).get("totalTokenCount", 0)
    elif prov == "anthropic":
        text, used = "".join(b.get("text", "") for b in d["content"]), u.get("input_tokens", 0) + u.get("output_tokens", 0)
    else:
        text, used = d["choices"][0]["message"].get("content") or "", u.get("total_tokens", 0)
    if not text.strip():
        raise ValueError("respuesta vacía")
    return text.strip(), used or (len(system) + len(json.dumps(msgs[:-1] if images else msgs)) + len(text)) // 4

# ---------- caché ----------
PERSONAL = re.compile(r"@|\d{6,}|\b(mi|mis|yo|me|nuestr\w+|tengo|vendi\w*|hoy|ayer|stock|cliente\w*|deb\w+|deuda\w*|clave|contrasena|es[eoa]s?|ant\w*rior)\b")
STOP = set("el la los las un una de del en y o a que como se para por con al es son".split())

def normalize(q):
    q = "".join(c for c in unicodedata.normalize("NFD", q.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^\w\s@]", " ", q).split())

def cache_lookup(c, q):
    row = c.execute("SELECT id, answer, model_used FROM chat_cache WHERE normalized_question=?", (q,)).fetchone()
    if not row:
        words = set(q.split()) - STOP
        if len(words) >= 3:      # mismas palabras clave en otro orden
            for r in c.execute("SELECT id, answer, model_used, normalized_question FROM chat_cache ORDER BY hits DESC, id DESC LIMIT 300").fetchall():
                if set(r["normalized_question"].split()) - STOP == words:
                    row = r; break
    if row:
        c.execute("UPDATE chat_cache SET hits = hits + 1 WHERE id=?", (row["id"],))
    return row

def is_product(text, images):
    t = normalize(text)
    if re.match(r"(como|que|donde|cuando|por que|puedo)\b", t):
        return False
    return bool(images) or bool(re.match(r"(agreg|anad|carg|cre[aá]|sum|registr|anot|da de alta|dar de alta)\w*", t))

# ---------- plan y consumo ----------
def plan_of(c, u):
    a = billing.owner_access(c, u["store_id"]) or {}
    return "trial" if a.get("state") == "trial" else a.get("plan", "free")

def today():
    return (datetime.now(timezone.utc) - timedelta(hours=3)).date().isoformat()

def usage(c, u):
    plan = plan_of(c, u)
    c.execute("INSERT INTO user_usage(user_id,date,plan) VALUES (?,?,?) ON CONFLICT(user_id,date) DO NOTHING", (u["id"], today(), plan))
    r = c.execute("SELECT messages_used, tokens_used, own_messages, own_tokens FROM user_usage WHERE user_id=? AND date=?", (u["id"], today())).fetchone()
    return {"plan": plan, **PLANS[plan], **dict(r)}

def saved_key(c, u):
    r = c.execute("SELECT encrypted_key FROM user_api_keys WHERE user_id=?", (u["id"],)).fetchone()
    try:
        return _fernet().decrypt(r[0].encode()).decode() if r else ""
    except (InvalidToken, HTTPException):
        return ""

class Msg(BaseModel):
    role: str; content: str

class ChatIn(BaseModel):
    message: str = ""; images: list[str] = []; history: list[Msg] = []
    model: str = "auto"; key: str = ""; product: bool = False

class KeyIn(BaseModel):
    key: str = ""; save: bool = False

PRODUCT_SYSTEM = ('Extraé los productos a cargar del mensaje y las fotos. Respondé SOLO JSON: {"products":[{"name":"","price":null,"cost":null,'
                  '"stock":0,"category":"","description":"","image_indexes":[],"variants":[{"name":"","stock":0}]}],"question":""}. '
                  'No inventes precios ni cantidades. Si falta el nombre, dejá products vacío y preguntá en question.')

def add_products(u, text, images):
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1])
        items = [p for p in data.get("products") or [] if isinstance(p, dict)]
    except (ValueError, AttributeError):
        return "No pude entender el producto. Probá así: «Agregá 10 remeras a $5000».", []
    actions = []
    for item in items[:10]:
        out, ui = ai_agent.run_tool(u["store_id"], "create_product", item, images)
        actions.append(ui or {"ok": False, "text": str(out.get("error", "No se pudo crear."))})
    ok = sum(1 for a in actions if a.get("ok"))
    return (f"Cargué {ok} de {len(actions)} producto(s)." if actions else data.get("question") or "¿Qué producto querés agregar?"), actions

def make_router(current_user):
    R = APIRouter(prefix="/api/chat")

    @R.post("/state")
    def state(d: KeyIn, u=Depends(current_user)):
        with db.conn() as c:
            info, stored = usage(c, u), saved_key(c, u)
        own = clean(d.key) or stored
        found = {}
        for key, prov in ([(own, detect(own))] if detect(own) else []) + system_keys():
            try:
                for m in models(key, prov):
                    mine = key == own
                    if m["id"] not in found:
                        need = next((p["label"] for p in PLANS.values() if m["tier"] in p["tiers"]), "")
                        found[m["id"]] = {**m, "own": mine, "locked": "" if mine or (not own and m["tier"] in info["tiers"]) else need}
            except (requests.RequestException, KeyError, ValueError):
                continue
        return {"usage": info, "models": list(found.values()), "provider": NAMES.get(detect(own)), "saved": bool(stored)}

    @R.post("/key")
    def set_key(d: KeyIn, u=Depends(current_user)):
        with db.conn() as c:
            key = clean(d.key) or saved_key(c, u)
        prov = detect(key)
        if not prov:
            raise HTTPException(400, "No reconozco el formato de esa clave.")
        try:
            _models.pop(key, None); count = len(models(key, prov))
        except (requests.RequestException, KeyError, ValueError) as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            raise HTTPException(400, f"{NAMES[prov]} no aceptó la clave" + (f" (error {code})." if code else ": no respondió."))
        if d.save:
            enc = _fernet().encrypt(key.encode()).decode()
            with db.conn() as c:
                c.execute("INSERT INTO user_api_keys(user_id,provider,encrypted_key,updated_at) VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
                          "provider=excluded.provider, encrypted_key=excluded.encrypted_key, updated_at=excluded.updated_at", (u["id"], prov, enc, today()))
        return {"provider": NAMES[prov], "models": count}

    @R.delete("/key")
    def delete_key(u=Depends(current_user)):
        with db.conn() as c:
            c.execute("DELETE FROM user_api_keys WHERE user_id=?", (u["id"],))
        return {"ok": True}

    @R.post("")
    def chat(d: ChatIn, u=Depends(current_user)):
        text = d.message.strip()
        if not (text or d.images) or len(text) > MAX_INPUT:
            raise HTTPException(400, f"Escribí un mensaje de hasta {MAX_INPUT} caracteres.")
        if len(d.images) > ai_agent.MAX_IMAGES or any(len(i) > 450_000 or not ai_agent.IMG.match(i) for i in d.images):
            raise HTTPException(400, "Revisá las fotos: hay demasiadas o pesan más de 450 KB.")
        if not ai_agent.rate_ok(u["store_id"]):
            raise HTTPException(429, "Vas muy rápido: esperá unos minutos.")
        q = normalize(text)
        design = bool(re.search(r"\bcanva\b", q))      # pedido para el conector: tiene prioridad sobre el alta de productos
        if design and not canva.connected(u["id"]):
            with db.conn() as c:
                info = usage(c, u)
            return {"reply": "Primero conectá tu cuenta de Canva desde «Conectores».", "cached": False, "model": "Affari", "actions": [], "usage": info}
        product = not design and (d.product or is_product(text, d.images))
        general = not design and not product and len(q.split()) >= 3 and not PERSONAL.search(q)
        with db.conn() as c:
            info, own = usage(c, u), clean(d.key) or saved_key(c, u)
            hit = cache_lookup(c, q) if general else None
        if hit:
            return {"reply": hit["answer"], "cached": True, "model": hit["model_used"], "actions": [], "usage": info}
        plan = PLANS[info["plan"]]
        msgs = [] if general or product else [{"role": m.role, "content": m.content[:MAX_INPUT]} for m in d.history[-HISTORY:] if m.role in ("user", "assistant")]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        msgs.append({"role": "user", "content": text or "Cargá el producto de la foto."})
        system = PRODUCT_SYSTEM if product else SYSTEM
        if design:
            system = canva.SYSTEM.format(products=json.dumps(canva.product_names(u["store_id"]), ensure_ascii=False))
        max_out = MAX_OUT_PRODUCT if product else MAX_OUT
        if not own and product:     # no cuenta como pregunta ni descuenta tokens
            with db.conn() as c:
                ok = plan["tiers"] and c.execute("UPDATE user_usage SET product_adds=product_adds+1 WHERE user_id=? AND date=? AND product_adds<?",
                                                 (u["id"], today(), PRODUCT_DAILY)).rowcount
            if not ok:
                raise HTTPException(429, "Llegaste al tope diario de altas con IA. Podés cargarlos a mano en Stock o usar tu API key.")
        elif not own:
            estimate = (len(system) + sum(len(m["content"]) for m in msgs)) // 3 + 800 * len(d.images)
            max_out = min(max_out, info["tokens"] - info["tokens_used"] - estimate)
            with db.conn() as c:       # comprueba el uso disponible y cuenta el mensaje (solo informativo)
                ok = max_out >= (250 if product else 60) and c.execute(
                    "UPDATE user_usage SET messages_used=messages_used+1, plan=? WHERE user_id=? AND date=? AND tokens_used<?",
                    (info["plan"], u["id"], today(), plan["tokens"])).rowcount
            if not ok:
                raise HTTPException(429, "Llegaste al límite diario de tu plan. Podés conectar tu propia API key.")
        options = []
        for key, prov in ([(own, detect(own))] if own else system_keys()):
            if not prov:
                continue
            try:
                options += [(key, m) for m in models(key, prov) if (own or m["tier"] in plan["tiers"]) and (product or d.model in ("auto", m["id"]))]
            except (requests.RequestException, KeyError, ValueError):
                continue
        if product:                     # siempre el menos potente; los demás solo si ese falla (p. ej. no ve fotos)
            options.sort(key=lambda o: (["light", "standard", "premium"].index(o[1]["tier"]), o[1]["isPaid"]))
        elif d.model == "auto":          # reparte el fallback entre claves antes que entre modelos de una misma clave
            seen = {}
            ranked = [(seen.setdefault(k, []).append(m) or len(seen[k]), i, k, m) for i, (k, m) in enumerate(options)]
            options = [(k, m) for _, _, k, m in sorted(ranked, key=lambda x: x[:2])]
        for key, m in options[: (4 if product else 3 if own else plan["tries"])]:
            try:
                reply, used = call(key, m["provider"], m["model"], system, msgs, max_out, d.images)
                break
            except (requests.RequestException, KeyError, ValueError, IndexError):
                continue
        else:
            if not own:
                with db.conn() as c:
                    col = "product_adds" if product else "messages_used"
                    c.execute(f"UPDATE user_usage SET {col}={col}-1 WHERE user_id=? AND date=?", (u["id"], today()))
            raise HTTPException(502, "Tu clave no respondió con ese modelo." if own else "No hay un modelo disponible ahora. Probá en unos minutos.")
        cols = ("own_messages=own_messages+1, own_tokens=own_tokens+?" if own else "tokens_used=tokens_used+?")
        with db.conn() as c:
            if not product:
                c.execute(f"UPDATE user_usage SET {cols} WHERE user_id=? AND date=?", (used, u["id"], today()))
            if general and not own:
                c.execute("INSERT INTO chat_cache(normalized_question,answer,model_used) VALUES (?,?,?) ON CONFLICT(normalized_question) DO NOTHING", (q, reply, m["model"]))
        actions = []
        if product:
            reply, actions = add_products(u, reply, d.images)
        elif design:
            reply, actions = canva.create_from_reply(u, reply)
        with db.conn() as c:
            info = usage(c, u)
        return {"reply": reply, "cached": False, "product": product, "model": m["model"], "actions": actions, "usage": info}

    return R
