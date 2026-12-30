"""Planes, prueba gratis de 7 días, lista VIP y cobros con Mercado Pago (Checkout Pro).

Estado de acceso de un usuario (en orden de prioridad):
  vip   → su email está en ADMIN_VIP_EMAILS: plan Negocio permanente, sin cobros ni vencimiento.
  paid  → plan 'pro'/'negocio' con plan_expires_at en el futuro.
  trial → dentro de los 7 días desde el registro: todo desbloqueado (equivale a Pro).
  free  → Caja, Cuaderno de fiados y hasta 50 productos. Lo demás queda bloqueado.
"""
import hashlib, hmac, os, re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

try:
    TZ = ZoneInfo(os.getenv("APP_TZ", "America/Argentina/Buenos_Aires"))
except Exception:                      # Windows sin el paquete tzdata: Argentina es UTC-3 todo el año (sin horario de verano)
    TZ = timezone(timedelta(hours=-3))
TRIAL_DAYS = int(os.getenv("TRIAL_DAYS", "7"))
PLAN_DAYS = int(os.getenv("PLAN_DAYS", "30"))
CARD_TRIAL_DAYS = int(os.getenv("CARD_TRIAL_DAYS", "30"))   # días extra al conectar la tarjeta (una sola vez)
SUB_PLAN = "pro"                                              # plan que se cobra al terminar esos días
FREE_PRODUCT_LIMIT = 50
CATALOG_LIMITS = {"free": 0, "pro": 2, "negocio": 5}
PRICES = {"pro": float(os.getenv("PRO_PRICE", "9900")), "negocio": float(os.getenv("NEGOCIO_PRICE", "19900"))}
TITLES = {"pro": "Affari Pro", "negocio": "Affari Negocio"}

# Funciones avanzadas: se desbloquean con trial / Pro / Negocio. Gratis solo conserva caja, fiados y hasta 50 productos.
FEATURES = ("ai", "catalog", "studio", "reports", "reminders", "advanced")
# Prefijo de ruta de la API → función que lo exige (lo aplica el middleware de app.py). «advanced» = flujo de caja, proveedores, deudas y comprobantes.
GATES = (("/api/ai", "ai"), ("/api/reports", "reports"), ("/api/catalogs", "catalog"),
         ("/api/cashflow", "advanced"), ("/api/suppliers", "advanced"), ("/api/debts", "advanced"),
         ("/api/invoices", "advanced"), ("/api/fiscal", "advanced"))
LOCK_MSG = "Esta función es parte de los planes Pro y Negocio. Elegí un plan para desbloquearla."

def vip_emails():
    return {e.strip().lower() for e in os.getenv("ADMIN_VIP_EMAILS", "").split(",") if e.strip()}

# ---------- fechas (se guardan como texto «AAAA-MM-DD HH:MM:SS» en hora de APP_TZ, igual que created_at) ----------
def now(): return datetime.now(TZ)
def fmt(dt): return dt.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")
def parse(v):
    if not v: return None
    if isinstance(v, datetime): return v if v.tzinfo else v.replace(tzinfo=TZ)
    try: return datetime.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
    except ValueError: return None
def trial_end_str(): return fmt(now() + timedelta(days=TRIAL_DAYS))

# ---------- estado de acceso ----------
def access(row):
    """row: email, created_at, plan, plan_expires_at, trial_ends_at → dict que viaja al navegador (campo `billing`)."""
    t = now()
    email = (row["email"] or "").lower()
    trial_end = parse(row["trial_ends_at"]) or ((parse(row["created_at"]) or t) + timedelta(days=TRIAL_DAYS))
    exp = parse(row["plan_expires_at"])
    plan, state, until = "free", "free", None
    if email in vip_emails():
        plan, state = "negocio", "vip"
    elif row["plan"] in PRICES and exp and exp > t:
        plan, state, until = row["plan"], "paid", exp
    elif t < trial_end:
        plan, state, until = "pro", "trial", trial_end
    full = plan != "free"
    status = row["sub_status"]
    # Oferta de 30 días con tarjeta: prueba terminada, sin plan y sin haber pagado ni suscripto antes
    offer = state == "free" and t >= trial_end and status in (None, "pending") and not exp
    subscription = None
    if status in ("authorized", "paused", "cancelled"):
        subscription = {"status": status, "next_charge": row["sub_next_charge"], "price": PRICES[SUB_PLAN]}
    return {"offer": offer, "card_trial_days": CARD_TRIAL_DAYS, "subscription": subscription,
            "plan": plan, "state": state, "features": list(FEATURES) if full else [],
            "product_limit": None if full else FREE_PRODUCT_LIMIT,
            "catalog_limit": CATALOG_LIMITS[plan],
            "until": fmt(until) if until else None,
            "days_left": max(0, (until - t).days + (1 if (until - t).seconds else 0)) if until else None,
            "trial_ends_at": fmt(trial_end), "prices": PRICES}

def allows(b, feature): return feature in b["features"]

def gate_for(path):
    return next((f for p, f in GATES if path == p or path.startswith(p + "/") or path.startswith(p + ".")), None)

def owner_access(c, store_id):
    r = c.execute("SELECT u.email, u.created_at, u.plan, u.plan_expires_at, u.trial_ends_at, u.sub_status, u.sub_next_charge FROM users u JOIN stores s ON s.user_id=u.id WHERE s.id=?", (store_id,)).fetchone()
    return access(r) if r else None

def check_product_limit(c, u):
    lim = u["billing"]["product_limit"]
    if lim is not None and c.execute("SELECT COUNT(*) FROM products WHERE store_id=?", (u["store_id"],)).fetchone()[0] >= lim:
        raise HTTPException(402, f"El plan gratis permite hasta {lim} productos. Pasá a Pro para cargar productos ilimitados.")

def migrate(c):
    """Usuarios que ya existían antes de este cambio reciben 7 días de prueba desde el despliegue (si no, quedarían bloqueados al instante)."""
    c.execute("UPDATE users SET trial_ends_at=? WHERE trial_ends_at IS NULL", (trial_end_str(),))
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_mp ON payments(mp_payment_id)")

# ---------- Suscripción (débito automático) ----------
def parse_iso(v):
    try: return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(TZ)
    except ValueError: return None

def apply_subscription(c, pre):
    """Guarda en el usuario el estado de una suscripción consultada a Mercado Pago. Devuelve el id de usuario (o None)."""
    m = re.match(r"^(\d+)\|pro$", pre.get("external_reference") or "")
    if not m: return None
    uid, sid, status = int(m.group(1)), str(pre.get("id")), pre.get("status")
    u = c.execute("SELECT plan_expires_at, sub_id, sub_status, sub_next_charge FROM users WHERE id=?", (uid,)).fetchone()
    if not u: return None
    if sid != u["sub_id"]:
        if status != "authorized": return uid
        if u["sub_status"] == "authorized":          # segunda suscripción del mismo usuario: se corta para no cobrar doble
            _mp("PUT", f"/preapproval/{sid}", json={"status": "cancelled"})
            return uid
    nxt = parse_iso(pre.get("next_payment_date") or (pre.get("auto_recurring") or {}).get("start_date"))
    nxt_s = fmt(nxt) if nxt else u["sub_next_charge"]
    if status == "authorized":
        if sid != u["sub_id"] or u["sub_status"] in (None, "pending"):   # primera activación: empiezan los 30 días
            first = nxt or now() + timedelta(days=CARD_TRIAL_DAYS)
            c.execute("UPDATE users SET plan=?, plan_expires_at=? WHERE id=?", (SUB_PLAN, fmt(first + timedelta(days=1)), uid))   # 1 día de margen para que entre el cobro
        c.execute("UPDATE users SET sub_id=?, sub_status=?, sub_next_charge=? WHERE id=?", (sid, status, nxt_s, uid))
    elif status in ("cancelled", "paused"):
        c.execute("UPDATE users SET sub_status=? WHERE id=?", (status, uid))
        end, exp = parse(u["sub_next_charge"]), parse(u["plan_expires_at"])
        if status == "cancelled" and end and exp and end > now():          # conserva el acceso hasta la fecha, sin el día de margen
            c.execute("UPDATE users SET plan_expires_at=? WHERE id=?", (fmt(min(end, exp)), uid))
    return uid

def credit(c, uid, plan, pid, amount, recurring):
    """Acredita un pago aprobado una sola vez."""
    if c.execute("SELECT id FROM payments WHERE mp_payment_id=?", (pid,)).fetchone(): return
    u = c.execute("SELECT plan, plan_expires_at FROM users WHERE id=?", (uid,)).fetchone()
    if not u: return
    cur = parse(u["plan_expires_at"])
    if recurring:                                  # cobro mensual: cubre hasta el próximo (mes de 31 días + 1 de margen)
        end = now() + timedelta(days=32)
        if cur and cur > end: end = cur
    else:
        start = cur if (cur and cur > now() and u["plan"] == plan) else now()    # renovar el mismo plan suma 30 días al vencimiento
        end = start + timedelta(days=PLAN_DAYS)
    c.execute("INSERT INTO payments(user_id,plan,mp_payment_id,status,amount) VALUES (?,?,?,?,?)", (uid, plan, pid, "approved", amount))
    c.execute("UPDATE users SET plan=?, plan_expires_at=? WHERE id=?", (plan, fmt(end), uid))

# ---------- Mercado Pago ----------
MP = "https://api.mercadopago.com"
def _token():
    t = os.getenv("MP_ACCESS_TOKEN", "").strip()
    if not t: raise HTTPException(503, "Los pagos todavía no están configurados. Escribinos y lo resolvemos.")
    return t
def _mp(method, path, **kw):
    r = requests.request(method, MP + path, headers={"Authorization": f"Bearer {_token()}"}, timeout=15, **kw)
    return r
def base_url(request: Request):
    return (os.getenv("APP_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or str(request.base_url)).rstrip("/")   # Render define RENDER_EXTERNAL_URL solo

class CheckoutIn(BaseModel):
    plan: str

def _valid_signature(request: Request, data_id: str):
    """Si definís MP_WEBHOOK_SECRET (Mercado Pago > Tus integraciones > Webhooks), se exige la firma x-signature."""
    secret = os.getenv("MP_WEBHOOK_SECRET", "").strip()
    if not secret: return True
    sig = dict(p.split("=", 1) for p in request.headers.get("x-signature", "").split(",") if "=" in p)
    manifest = f"id:{data_id.lower()};request-id:{request.headers.get('x-request-id', '')};ts:{sig.get('ts', '')};"
    mine = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(mine, sig.get("v1", ""))

def make_router(current_user, forget_user, db):
    R = APIRouter(prefix="/api/billing")

    @R.post("/checkout")
    def checkout(d: CheckoutIn, request: Request, u=Depends(current_user)):
        plan = d.plan.strip().lower()
        if plan not in PRICES: raise HTTPException(400, "Plan inválido.")
        if u["billing"]["state"] == "vip": raise HTTPException(400, "Tu cuenta ya tiene acceso total, no necesitás pagar.")
        if (u["billing"]["subscription"] or {}).get("status") == "authorized":
            raise HTTPException(400, "Ya tenés una suscripción activa. Cancelala antes de pagar otro plan.")
        base = base_url(request); https = base.startswith("https://")
        pref = {"items": [{"id": plan, "title": f"{TITLES[plan]} · {PLAN_DAYS} días", "quantity": 1, "currency_id": "ARS", "unit_price": PRICES[plan]}],
                "payer": {"email": u["email"]}, "external_reference": f"{u['id']}|{plan}", "statement_descriptor": "AFFARI",
                "back_urls": {k: f"{base}/?pago={v}" for k, v in (("success", "ok"), ("pending", "pendiente"), ("failure", "error"))}}
        if https:                                  # Mercado Pago no acepta URLs locales para auto_return ni webhooks
            pref["auto_return"] = "approved"
            pref["notification_url"] = f"{base}/api/billing/webhook"
        r = _mp("POST", "/checkout/preferences", json=pref)
        if r.status_code >= 300:
            raise HTTPException(502, "Mercado Pago no pudo crear el pago. Probá de nuevo en un momento.")
        j = r.json()
        return {"init_point": j["init_point"]}     # en pruebas con credenciales TEST, usá j["sandbox_init_point"]

    @R.post("/webhook")
    async def webhook(request: Request):
        q = request.query_params
        try: body = await request.json()
        except Exception: body = {}
        kind = body.get("type") or q.get("type") or q.get("topic")
        pid = str((body.get("data") or {}).get("id") or q.get("data.id") or q.get("id") or "")
        sub_kind = kind in ("subscription_preapproval", "subscription_authorized_payment")
        if not re.match(r"^[A-Za-z0-9]+$", pid) or not (sub_kind or (kind == "payment" and pid.isdigit())):
            return {"ok": True}                    # otros avisos (merchant_order, etc.): se ignoran
        if not _valid_signature(request, pid): raise HTTPException(401, "Firma inválida")

        def fetch(path):                           # el estado real se consulta a Mercado Pago: no se confía en lo que llega en el aviso
            r = _mp("GET", path)
            if r.status_code != 200: raise HTTPException(502, "No se pudo consultar Mercado Pago")   # MP reintenta
            return r.json()

        uid = None
        if kind == "subscription_preapproval":
            pre = fetch(f"/preapproval/{pid}")
            with db.conn() as c:
                uid = apply_subscription(c, pre)
        elif kind == "subscription_authorized_payment":
            ap = fetch(f"/authorized_payments/{pid}")
            pay = ap.get("payment") or {}
            if pay.get("status") != "approved": return {"ok": True}
            pre = fetch(f"/preapproval/{ap.get('preapproval_id')}")
            with db.conn() as c:
                uid = apply_subscription(c, pre)
                if uid: credit(c, uid, SUB_PLAN, str(pay.get("id")), float(ap.get("transaction_amount") or 0), True)
        else:
            p = fetch(f"/v1/payments/{pid}")
            m = re.match(r"^(\d+)\|(pro|negocio)$", p.get("external_reference") or "")
            if not m: return {"ok": True}
            uid, plan, status = int(m.group(1)), m.group(2), p.get("status")
            amount = float(p.get("transaction_amount") or 0)
            with db.conn() as c:
                if status == "approved" and amount + 0.01 >= PRICES[plan]:   # montos menores (validación de tarjeta) se ignoran
                    credit(c, uid, plan, pid, amount, p.get("operation_type") == "recurring_payment")
                elif status in ("refunded", "charged_back") and c.execute("SELECT id FROM payments WHERE mp_payment_id=?", (pid,)).fetchone():
                    c.execute("UPDATE payments SET status=? WHERE mp_payment_id=?", (status, pid))
                    c.execute("UPDATE users SET plan='free', plan_expires_at=NULL WHERE id=?", (uid,))
        if uid: forget_user(uid)                   # el próximo request ya ve el plan nuevo (la caché de usuario dura 20 s)
        return {"ok": True}

    def sub_id(uid):
        with db.conn() as c:
            return c.execute("SELECT sub_id, sub_status FROM users WHERE id=?", (uid,)).fetchone()

    @R.post("/subscribe")
    def subscribe(request: Request, u=Depends(current_user)):
        if not u["billing"]["offer"]:
            raise HTTPException(400, "Esta oferta no está disponible para tu cuenta.")
        base = base_url(request)
        if not base.startswith("https://"):
            raise HTTPException(503, "Las suscripciones necesitan un dominio https.")
        old = sub_id(u["id"])
        if old["sub_id"]:
            _mp("PUT", f"/preapproval/{old['sub_id']}", json={"status": "cancelled"})   # intento anterior sin terminar
        start = (now() + timedelta(days=CARD_TRIAL_DAYS)).isoformat(timespec="milliseconds")
        r = _mp("POST", "/preapproval", json={
            "reason": f"{TITLES[SUB_PLAN]} · suscripción mensual", "external_reference": f"{u['id']}|{SUB_PLAN}",
            "payer_email": u["email"], "back_url": f"{base}/?suscripcion=ok", "status": "pending",
            "auto_recurring": {"frequency": 1, "frequency_type": "months", "start_date": start,
                               "transaction_amount": PRICES[SUB_PLAN], "currency_id": "ARS"}})
        if r.status_code >= 300:
            raise HTTPException(502, "Mercado Pago no pudo iniciar la suscripción. Probá de nuevo en un momento.")
        j = r.json()
        with db.conn() as c:
            c.execute("UPDATE users SET sub_id=?, sub_status='pending', sub_next_charge=NULL WHERE id=?", (str(j["id"]), u["id"]))
        forget_user(u["id"])
        return {"init_point": j["init_point"]}

    @R.post("/subscription/sync")
    def sync(u=Depends(current_user)):
        """Al volver de Mercado Pago: consulta el estado sin depender del webhook."""
        row = sub_id(u["id"])
        if row["sub_id"]:
            r = _mp("GET", f"/preapproval/{row['sub_id']}")
            if r.status_code == 200:
                with db.conn() as c:
                    apply_subscription(c, r.json())
                forget_user(u["id"])
        return {"status": sub_id(u["id"])["sub_status"]}

    @R.post("/subscription/cancel")
    def cancel(u=Depends(current_user)):
        row = sub_id(u["id"])
        if not row["sub_id"] or row["sub_status"] not in ("authorized", "paused"):
            raise HTTPException(400, "No tenés una suscripción activa.")
        r = _mp("PUT", f"/preapproval/{row['sub_id']}", json={"status": "cancelled"})
        if r.status_code >= 300:
            raise HTTPException(502, "No se pudo cancelar. Probá de nuevo o cancelala desde tu cuenta de Mercado Pago.")
        with db.conn() as c:
            apply_subscription(c, {"id": row["sub_id"], "status": "cancelled", "external_reference": f"{u['id']}|{SUB_PLAN}"})
        forget_user(u["id"])
        return {"ok": True}

    return R
