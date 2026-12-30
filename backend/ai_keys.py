"""Cliente de IA: Pollinations.ai (API compatible con OpenAI) con rotación de claves.

Variable de entorno: POLLINATIONS (una o varias claves secretas «sk_…», separadas por coma).
Opcional: POLLINATIONS_MODELS (por defecto «openai,openai-fast»; admiten herramientas e imágenes).
Si las claves del servidor se quedan sin saldo se usan las propias del negocio (tabla ai_keys).
Solo usa la librería estándar (urllib).
"""
import base64, io, json, logging, os, re, threading, time, urllib.error, urllib.request
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("affari.ai.keys")
API = os.getenv("POLLINATIONS_API_URL", "https://gen.pollinations.ai").rstrip("/")
MODELS = [m.strip() for m in os.getenv("POLLINATIONS_MODELS", "openai,openai-fast").split(",") if m.strip()]
TIMEOUT = int(os.getenv("AI_TIMEOUT", "45"))
BUDGET = int(os.getenv("AI_BUDGET", "80"))     # segundos máximos por pedido (gunicorn corta a los 120)
UA = "Affari/1.0"

def parse_keys(raw):
    return [k for k in re.split(r"[,\s;]+", raw or "") if k]

def valid_key(key):
    """Solo claves secretas de Pollinations: una clave vieja de otro proveedor nunca se envía."""
    return (key or "").startswith("sk_")

def server_keys():
    return list(dict.fromkeys(k for k in parse_keys(os.getenv("POLLINATIONS", "")) if valid_key(k)))

def provider_of(key):
    return "pollinations" if valid_key(key) else "anterior"

def mask(key):
    return key[:5] + "…" + key[-4:] if len(key) > 12 else "…"

class AIError(Exception):
    """kind: quota | invalid | model | transient | fatal."""
    def __init__(self, kind, message, retry=0, status=0):
        super().__init__(message); self.kind, self.retry, self.status = kind, retry, status

class AllKeysExhausted(Exception):
    pass

# ---------------------------------------------------------------- estado de cuotas (en memoria, por proceso)
_cool, _lock = {}, threading.Lock()

def cooling(key):
    with _lock:
        return _cool.get(key, 0) > time.time()

def cool(key, seconds):
    with _lock:
        _cool[key] = time.time() + max(5, seconds)

def reset_cooldowns():
    with _lock:
        _cool.clear()

def available_server_keys():
    return [k for k in server_keys() if not cooling(k)]

def pool_status(own_keys):
    sk, own = server_keys(), [k for k in own_keys if valid_key(k)]
    return {"server_total": len(sk), "server_available": len([k for k in sk if not cooling(k)]),
            "own_available": len([k for k in own if not cooling(k)]), "own_total": len(own), "models": MODELS}

def ordered_keys(own_keys):
    """Primero las del servidor; las propias del negocio solo si las del sistema no alcanzan."""
    out = [k for k in server_keys() if not cooling(k)]
    return out + [k for k in own_keys if valid_key(k) and not cooling(k) and k not in out]

# ---------------------------------------------------------------- HTTP
def _classify(status, body):
    try:
        err = json.loads(body).get("error") or {}
    except (ValueError, AttributeError):
        err = {}
    msg = str((err.get("message") if isinstance(err, dict) else err) or body[:200])
    if status == 402:                     # sin saldo (Pollen)
        return AIError("quota", msg, 3600, status)
    if status == 429:
        return AIError("quota", msg, 65, status)
    if status == 401:
        return AIError("invalid", msg, 6 * 3600, status)
    if status in (403, 404) or (status == 400 and "model" in msg.lower()):
        return AIError("model", msg, 0, status)
    if status >= 500:
        return AIError("transient", msg, 20, status)
    return AIError("fatal", msg, 0, status)

def _request(path, key, payload=None, timeout=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json", "User-Agent": UA, "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout or TIMEOUT) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise _classify(e.code, e.read().decode("utf-8", "replace"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise AIError("transient", f"Sin conexión con el servicio de IA: {e}", 10)

def verify_key(key):
    """Comprueba la clave sin gastar saldo."""
    if not valid_key(key) or not _request("/account/key", key).get("valid"):
        raise AIError("invalid", "Clave inválida")
    return True

# ---------------------------------------------------------------- traducción formato interno <-> OpenAI
def _schema(node):
    """Esquema de herramientas interno (tipos en MAYÚSCULA) -> JSON Schema estándar."""
    if isinstance(node, list):
        return [_schema(x) for x in node]
    if not isinstance(node, dict):
        return node
    return {k: (str(v).lower() if k == "type" and isinstance(v, str) else _schema(v)) for k, v in node.items()}

def _tools(tools):
    out = []
    for t in tools or []:
        for f in t.get("functionDeclarations", []):
            out.append({"type": "function", "function": {"name": f["name"], "description": f.get("description", ""),
                                                           "parameters": _schema(f.get("parameters") or {"type": "object", "properties": {}})}})
    return out

def _image(mime, b64):
    """Se envían JPG/PNG tal cual; WebP/GIF se convierten a JPEG (formato seguro para todos los modelos). Devuelve data URL o None si no se pudo leer la foto."""
    if mime in ("image/jpeg", "image/png"):
        return f"data:{mime};base64,{b64}"
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
        buf = io.BytesIO(); im.save(buf, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return None

def _messages(contents, system):
    """Conversación en formato interno -> mensajes de chat de OpenAI (con llamadas a herramientas)."""
    msgs, n, pending = [{"role": "system", "content": system}], 0, []        # pending: (nombre, id) de las llamadas sin respuesta
    for c in contents:
        parts = c.get("parts") or []
        if c.get("role") == "model":
            text = "".join(p.get("text", "") for p in parts if "text" in p and not p.get("thought"))
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            m = {"role": "assistant", "content": text or None}
            if calls:
                pending, m["tool_calls"] = [], []
                for fc in calls:
                    n += 1; cid = f"call_{n}"; pending.append((fc.get("name"), cid))
                    m["tool_calls"].append({"id": cid, "type": "function", "function": {"name": fc.get("name"), "arguments": json.dumps(fc.get("args") or {}, ensure_ascii=False)}})
            elif not text:
                continue
            msgs.append(m)
        else:
            content = []
            for p in parts:
                if "functionResponse" in p:
                    fr = p["functionResponse"]
                    idx = next((i for i, (nm, _) in enumerate(pending) if nm == fr.get("name")), None)
                    cid = pending.pop(idx)[1] if idx is not None else f"call_{n}"
                    msgs.append({"role": "tool", "tool_call_id": cid, "content": json.dumps(fr.get("response"), ensure_ascii=False, default=str)})
                elif "text" in p:
                    content.append({"type": "text", "text": p["text"]})
                elif "inlineData" in p:
                    url = _image(p["inlineData"].get("mimeType", ""), p["inlineData"].get("data", ""))
                    if url: content.append({"type": "image_url", "image_url": {"url": url}})
            if content:
                msgs.append({"role": "user", "content": content[0]["text"] if len(content) == 1 and content[0]["type"] == "text" else content})
    return msgs

def _to_internal(res):
    """Respuesta de chat/completions -> formato de candidatos interno, que es el que entiende el resto de la app."""
    ch = (res.get("choices") or [{}])[0]
    m, parts = ch.get("message") or {}, []
    if m.get("content"):
        parts.append({"text": m["content"]})
    for tc in m.get("tool_calls") or []:
        f = tc.get("function") or {}
        try: args = json.loads(f.get("arguments") or "{}")
        except ValueError: args = {}
        parts.append({"functionCall": {"name": f.get("name"), "args": args if isinstance(args, dict) else {}}})
    fin = {"stop": "STOP", "tool_calls": "STOP", "length": "MAX_TOKENS", "content_filter": "SAFETY"}.get(ch.get("finish_reason"), ch.get("finish_reason"))
    return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": fin}]}

# ---------------------------------------------------------------- generación
def _try(key, payload, deadline):
    last = None
    for model in MODELS:
        for attempt in (1, 2):
            tmo = max(10, min(TIMEOUT, int(deadline - time.time())))
            try:
                return _to_internal(_request("/v1/chat/completions", key, {**payload, "model": model}, tmo))
            except AIError as e:
                last = e
                if e.kind == "transient" and attempt == 1 and time.time() < deadline:
                    time.sleep(1.5); continue
                break
        if last.kind not in ("model", "transient") or time.time() > deadline:
            break
    raise last

def generate(contents, system, tools, own_keys=(), generation=None):
    """Devuelve (respuesta_en_formato_interno, origen_de_clave: server | own)."""
    keys = ordered_keys(list(own_keys))
    if not keys:
        raise AllKeysExhausted()
    payload = {"messages": _messages(contents, system)}
    mx = (generation or {}).get("maxOutputTokens")
    if mx:
        payload["max_tokens"] = max(int(mx), 1500)      # los modelos que razonan gastan parte del cupo
    if tools:
        payload["tools"], payload["tool_choice"] = _tools(tools), "auto"
    last, deadline = None, time.time() + BUDGET
    for key in keys:
        if time.time() > deadline:
            break
        try:
            return _try(key, payload, deadline), ("server" if key in server_keys() else "own")
        except AIError as e:
            last = e
            log.warning("IA: la clave %s falló: %s %s", mask(key), e.kind, str(e)[:160])
            if e.kind in ("quota", "invalid"):
                cool(key, e.retry)
    if not ordered_keys(list(own_keys)):
        raise AllKeysExhausted()
    raise last or AIError("transient", "La IA tardó demasiado en responder.", 20)
