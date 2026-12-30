"""Historial de comprobantes (ventas y fiados) y marca de "enviado" para comprobantes y presupuestos.

Se monta desde app.py con `app.include_router(receipts.make_router(current_user))`.
Un comprobante se rearma desde las filas de `sales` (las de una misma venta comparten `ticket`); su número es el id de la primera fila.

  GET  /api/receipts              lista, más nuevos primero (sin ventas anuladas ni cobros de fiado)
  POST /api/receipts/{n}/sent     {sent: true|false}
  POST /api/quotes/{id}/sent      {sent: true|false}
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
import database as db

SALE = "s.kind IN ('entrada','fiado') AND s.is_payment=0 AND s.voided_at IS NULL"
r2 = lambda x: round(float(x or 0), 2)


class SentIn(BaseModel):
    sent: bool = True


def _build(rows):
    """rows: filas de una misma venta, ordenadas por id."""
    first = rows[0]
    items, subtotal, total = [], 0.0, 0.0
    for r in rows:
        qty = r["qty"] or 1
        name = r["product_name"] or r["concept"]
        if r["variant_name"]:
            name = f"{name} ({r['variant_name']})"
        gross = r2(r["amount"] + (r["discount"] or 0))
        items.append({"name": name, "qty": qty, "unit": gross / qty})
        subtotal += gross
        total += r["amount"]
    pick = lambda k: next((r[k] for r in rows if r[k]), None)
    paid = first["kind"] != "fiado"
    return {"number": first["id"], "created_at": first["created_at"], "sent_at": pick("sent_at"),
            "client": {"name": first["client_name"], "phone": first["client_phone"]} if first["client_name"] else None,
            "concept": pick("receipt_concept") or pick("ticket_concept") or "", "note": pick("receipt_note") or "",
            "paid": paid, "method": first["method"], "items": items,
            "subtotal": r2(subtotal), "discount": r2(subtotal - total), "total": r2(total)}


def make_router(current_user):
    R = APIRouter(prefix="/api")

    @R.get("/receipts")
    def list_receipts(u=Depends(current_user)):
        with db.conn() as c:
            rows = c.execute(f"""SELECT s.*, cl.name AS client_name, cl.phone AS client_phone FROM sales s
                                 LEFT JOIN clients cl ON cl.id = s.client_id
                                 WHERE s.store_id=? AND {SALE} ORDER BY s.id DESC LIMIT 1000""", (u["store_id"],)).fetchall()
        groups = {}
        for r in rows:
            groups.setdefault(r["ticket"] or r["id"], []).insert(0, r)
        return [_build(g) for g in groups.values()][:300]

    @R.post("/receipts/{number}/sent")
    def receipt_sent(number: int, d: SentIn, u=Depends(current_user)):
        sid, when = u["store_id"], datetime.now().strftime("%Y-%m-%d %H:%M:%S") if d.sent else None
        with db.conn() as c:
            r = c.execute("SELECT id, ticket FROM sales WHERE id=? AND store_id=?", (number, sid)).fetchone()
            if not r:
                raise HTTPException(404, "El comprobante no existe.")
            col, val = ("ticket", r["ticket"]) if r["ticket"] else ("id", r["id"])
            c.execute(f"UPDATE sales SET sent_at=? WHERE store_id=? AND {col}=?", (when, sid, val))
        return {"sent_at": when}

    @R.post("/quotes/{qid}/sent")
    def quote_sent(qid: int, d: SentIn, u=Depends(current_user)):
        when = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if d.sent else None
        with db.conn() as c:
            if not c.execute("UPDATE quotes SET sent_at=? WHERE id=? AND store_id=?", (when, qid, u["store_id"])).rowcount:
                raise HTTPException(404, "El presupuesto no existe.")
        return {"sent_at": when}

    return R
