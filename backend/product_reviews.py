"""Estrellas y comentarios de productos. Leer es público; opinar requiere cuenta y el dueño no puede opinar de lo suyo."""
import base64, re
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
import database as db


class ReviewIn(BaseModel):
    stars: float
    comment: str = ""


def make_router(current_user):
    R = APIRouter(prefix="/api/reviews")

    def product(c, pid):
        p = c.execute("SELECT s.user_id FROM products p JOIN stores s ON s.id=p.store_id WHERE p.id=? AND p.active=1", (pid,)).fetchone()
        if not p:
            raise HTTPException(404, "Producto inexistente.")
        return p

    @R.get("/{pid}")
    def list_reviews(pid: int):
        with db.conn() as c:
            product(c, pid)
            rows = c.execute("""SELECT r.id, r.stars, r.comment, u.name, CASE WHEN u.photo IS NULL OR u.photo='' THEN 0 ELSE 1 END AS has_photo
                                FROM reviews r JOIN users u ON u.id=r.user_id WHERE r.product_id=? ORDER BY r.id DESC LIMIT 100""", (pid,)).fetchall()
        return [dict(r) for r in rows]

    @R.get("/{pid}/me")
    def mine(pid: int, u=Depends(current_user)):
        with db.conn() as c:
            owner = product(c, pid)["user_id"] == u["id"]
            r = c.execute("SELECT stars, comment FROM reviews WHERE product_id=? AND user_id=?", (pid, u["id"])).fetchone()
        return {"owner": owner, **(dict(r) if r else {})}

    @R.post("/{pid}")
    def save_review(pid: int, d: ReviewIn, u=Depends(current_user)):
        if not 1 <= d.stars <= 5 or d.stars * 2 != int(d.stars * 2):
            raise HTTPException(400, "Elegí de 1 a 5 estrellas.")
        with db.conn() as c:
            if product(c, pid)["user_id"] == u["id"]:
                raise HTTPException(403, "No podés valorar tus propios productos.")
            c.execute("""INSERT INTO reviews(product_id,user_id,stars,comment,created_at) VALUES (?,?,?,?,?)
                         ON CONFLICT(product_id,user_id) DO UPDATE SET stars=excluded.stars, comment=excluded.comment, created_at=excluded.created_at""",
                      (pid, u["id"], d.stars, d.comment.strip()[:500], datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))
        return {"ok": True}

    @R.get("/photo/{rid}")
    def photo(rid: int):
        with db.conn() as c:
            r = c.execute("SELECT u.photo FROM reviews r JOIN users u ON u.id=r.user_id WHERE r.id=?", (rid,)).fetchone()
        data = (r["photo"] if r else "") or ""
        m = re.match(r"^data:(image/[a-z]+);base64,(.+)$", data, re.S)
        if m:
            return Response(base64.b64decode(m.group(2)), media_type=m.group(1), headers={"Cache-Control": "no-store"})
        if data.startswith("https://"):
            return Response(status_code=302, headers={"Location": data})
        raise HTTPException(404, "Sin foto.")

    return R
