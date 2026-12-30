"""Recuperación de contraseña por email con Brevo. Variable de entorno: BREVO (clave API, «xkeysib-…»).
Opcional: BREVO_SENDER (email remitente verificado; si falta se usa el primer remitente activo de la cuenta)."""
import hashlib, html, json, logging, os, threading, time, urllib.error, urllib.request
import auth_handler as auth, database as db

log = logging.getLogger("affari.reset")
TTL = 60 * 30
_hits, _lock = {}, threading.Lock()

def api_key():
    return os.getenv("BREVO", "").strip()

def allow(key, limit, window=3600):
    """Límite en memoria: evita que alguien llene de correos una casilla o gaste la cuota de Brevo."""
    now = time.time()
    with _lock:
        if len(_hits) > 2000:
            _hits.clear()
        recent = [t for t in _hits.get(key, []) if now - t < window]
        ok = len(recent) < limit
        _hits[key] = recent + [now] if ok else recent
        return ok

def _brevo(path, body=None):
    req = urllib.request.Request("https://api.brevo.com/v3/" + path, data=json.dumps(body).encode() if body else None,
                                 headers={"api-key": api_key(), "content-type": "application/json", "accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read() or b"{}")

def _sender():
    mail = os.getenv("BREVO_SENDER", "").strip()
    if not mail:
        mail = next((s["email"] for s in _brevo("senders").get("senders", []) if s.get("active")), "")
    if not mail:
        raise RuntimeError("Brevo no tiene ningún remitente verificado")
    return {"name": "Affari", "email": mail}

def _fingerprint(password_hash):
    return hashlib.sha256(password_hash.encode()).hexdigest()[:20]

def send_link(email):
    """Se ejecuta en segundo plano. Nunca informa al visitante si el email existe."""
    try:
        with db.conn() as c:
            u = c.execute("SELECT id, name, password_hash FROM users WHERE email = ?", (email,)).fetchone()
        if not u:
            return
        # La dirección sale de la configuración, nunca de la cabecera Host (se podría falsificar)
        base = (os.getenv("APP_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://localhost:8000").rstrip("/")
        token = auth.create_ticket("reset", {"uid": u["id"], "fp": _fingerprint(u["password_hash"])}, TTL)
        link = f"{base}/#reset={token}"
        name = html.escape(u["name"].split(" ")[0])
        _brevo("smtp/email", {
            "sender": _sender(), "to": [{"email": email}], "subject": "Restablecé tu contraseña de Affari",
            "htmlContent": f"""<div style="font-family:Arial,sans-serif;max-width:480px;margin:auto;color:#0E241D">
<h2>Hola {name}</h2><p>Pediste cambiar tu contraseña de Affari.</p>
<p><a href="{link}" style="display:inline-block;background:#08765A;color:#fff;padding:13px 22px;border-radius:10px;text-decoration:none;font-weight:bold">Elegir contraseña nueva</a></p>
<p style="color:#586C65">El enlace vence en 30 minutos y sirve una sola vez. Si no lo pediste, ignorá este correo.</p></div>"""})
    except urllib.error.HTTPError as e:
        log.error("Brevo respondió %s: %s", e.code, e.read()[:300])
    except Exception:
        log.exception("No se pudo enviar el correo de recuperación")

def change_password(token, password):
    """Devuelve el id del usuario, o None si el enlace venció, es falso o ya se usó."""
    data = auth.read_ticket(token, "reset")
    if not data:
        return None
    with db.conn() as c:
        u = c.execute("SELECT password_hash FROM users WHERE id = ?", (data["uid"],)).fetchone()
        if not u or _fingerprint(u["password_hash"]) != data["fp"]:
            return None
        done = c.execute("UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                         (auth.hash_password(password), data["uid"], u["password_hash"]))
        return data["uid"] if done.rowcount else None
