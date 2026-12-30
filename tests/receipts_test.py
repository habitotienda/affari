"""python tests/receipts_test.py — historial de comprobantes y marca de enviado (necesita fastapi)."""
import os, sys, tempfile
tmp = tempfile.mktemp(suffix=".db"); os.environ["DATABASE_URL"] = f"sqlite:///{tmp}"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import app as A, database as db, receipts as rc, quotes as qt
db.init_db()
R = {r.path: r.endpoint for r in rc.make_router(None).routes}
U = {"store_id": 1, "id": 1}
with db.conn() as c:
    c.execute("INSERT INTO users(name,email,phone,password_hash) VALUES ('Ana','a@a.com','1155551234','x')")
    c.execute("INSERT INTO stores(user_id,name,type,slug) VALUES (1,'T','K','t')")
    for n in ("Remera", "Gorra"):
        c.execute("INSERT INTO products(store_id,name,price,cost,stock) VALUES (1,?,1000,400,10)", (n,))
sale = A.add_cart_sale(A.CartSaleIn(items=[A.CartItemIn(product_id=1, qty=2), A.CartItemIn(product_id=2, qty=1)],
                                    discount=300, concept="Regalo", note="Gracias"), U)
lst = R["/api/receipts"](U)
assert len(lst) == 1, lst
r = lst[0]
assert (r["number"], r["subtotal"], r["discount"], r["total"], r["concept"], r["note"], r["sent_at"]) == (sale["number"], 3000, 300, 2700, "Regalo", "Gracias", None), r
assert [i["qty"] for i in r["items"]] == [2, 1]
R["/api/receipts/{number}/sent"](r["number"], rc.SentIn(sent=True), U)
assert R["/api/receipts"](U)[0]["sent_at"]
assert R["/api/receipts"]({"store_id": 2}) == []
q = qt.make_router(None).routes
create = next(x.endpoint for x in q if x.path == "/api/quotes" and "POST" in x.methods)
new = create(qt.QuoteIn(items=[qt.QuoteItemIn(name="x", price=10)]), U)
assert new["sent_at"] is None
assert R["/api/quotes/{qid}/sent"](new["id"], rc.SentIn(sent=True), U)["sent_at"]
print("comprobantes ok")
