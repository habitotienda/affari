"""Avisos dentro de la app: opiniones sobre tus productos y novedades de Affari."""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends
from pydantic import BaseModel
import database as db

# Para avisar una actualización nueva, agregá una línea (fecha UTC, título, texto).
NEWS = [("2026-12-30 00:00:00", "Affari se actualizó", "Promos con hora límite, combos desde Stock, opiniones con estrellas y notificaciones.")]


class SeenIn(BaseModel):
    at: str


def make_router(current_user):
    R = APIRouter(prefix="/api/notifications")

    @R.get("")
    def listing(u=Depends(current_user)):
        with db.conn() as c:
            seen = c.execute("SELECT notif_seen FROM users WHERE id=?", (u["id"],)).fetchone()[0] or ""
            rows = c.execute("""SELECT r.stars, r.comment, r.created_at, p.name AS product, w.name AS who
                                FROM reviews r JOIN products p ON p.id=r.product_id JOIN users w ON w.id=r.user_id
                                WHERE p.store_id=? ORDER BY r.created_at DESC LIMIT 30""", (u["store_id"],)).fetchall()
            now = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")     # la agenda usa hora argentina
            due = c.execute("SELECT text, due FROM assistant_items WHERE user_id=? AND kind='agenda' AND done=0 AND due<>'' AND due<=? ORDER BY due DESC LIMIT 20", (u["id"], now)).fetchall()
        items = [{"at": str(r["created_at"]), "title": f'{r["who"]} valoró {r["product"]}', "text": f'{r["stars"]:g} ★ {r["comment"]}'.strip()} for r in rows]
        items += [{"at": (datetime.strptime(d["due"], "%Y-%m-%dT%H:%M") + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"), "title": "Recordatorio de tu agenda", "text": d["text"]} for d in due]
        items += [{"at": a, "title": t, "text": x} for a, t, x in NEWS]
        items.sort(key=lambda i: i["at"], reverse=True)
        for i in items:
            i["new"] = i["at"] > seen
        return items

    @R.post("/seen")
    def mark(d: SeenIn, u=Depends(current_user)):
        with db.conn() as c:
            c.execute("UPDATE users SET notif_seen=? WHERE id=?", (d.at[:19], u["id"]))
        return {"ok": True}

    return R
