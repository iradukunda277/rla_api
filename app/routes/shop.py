from __future__ import annotations

import secrets
import time
from typing import Any

from flask import Blueprint, jsonify, request, session

from app.db import db_cursor

shop_bp = Blueprint("shop_bp", __name__)


def _require_buyer_api():
    if session.get("user_id") is None:
        return jsonify({"success": False, "error": "Not logged in"}), 401

    role = (session.get("role") or "buyer").lower()
    if role != "buyer":
        return jsonify({"success": False, "error": "Only buyers can use cart / wishlist"}), 403

    return None


def _session_key() -> str:
    key = session.get("session_key")
    if not key:
        key = secrets.token_hex(16)
        session["session_key"] = key
    return key


def _table_exists(cur, table_name: str) -> bool:
    cur.execute(
        """
        SELECT COUNT(*) AS v
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
        """,
        (table_name,),
    )
    row = cur.fetchone() or {}
    return int(row.get("v") or 0) > 0


def _get_or_create_open_cart(cur, user_id: int | None, session_key: str) -> int:
    # Prefer open cart by user_id
    if user_id is not None and user_id != -1:
        cur.execute(
            "SELECT id FROM carts WHERE status='open' AND user_id=%s ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        row = cur.fetchone()
        if row:
            return int(row["id"])

    # Otherwise open cart by session_key
    cur.execute(
        "SELECT id, user_id FROM carts WHERE status='open' AND session_key=%s ORDER BY id DESC LIMIT 1",
        (session_key,),
    )
    row = cur.fetchone()
    if row:
        cart_id = int(row["id"])
        # Attach guest cart to user on login
        if user_id is not None and user_id != -1 and row.get("user_id") is None:
            cur.execute("UPDATE carts SET user_id=%s WHERE id=%s", (user_id, cart_id))
        return cart_id

    # Create new
    cur.execute(
        "INSERT INTO carts (user_id, session_key, status) VALUES (%s, %s, 'open')",
        (None if user_id == -1 else user_id, session_key),
    )
    return int(getattr(cur, "lastrowid", 0) or 0)


def _get_open_cart_id(cur, user_id: int | None, session_key: str) -> int | None:
    if user_id is not None and user_id != -1:
        cur.execute(
            "SELECT id FROM carts WHERE status='open' AND user_id=%s ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        row = cur.fetchone()
        if row:
            return int(row["id"])

    cur.execute(
        "SELECT id FROM carts WHERE status='open' AND session_key=%s ORDER BY id DESC LIMIT 1",
        (session_key,),
    )
    row = cur.fetchone()
    return int(row["id"]) if row else None


def _cart_summary(cur, cart_id: int) -> dict[str, Any]:
    cur.execute(
        """
        SELECT
          COALESCE(SUM(ci.quantity),0) AS items_count,
          COALESCE(SUM(ci.quantity * p.price),0) AS total
        FROM cart_items ci
        JOIN products p ON p.id = ci.product_id
        WHERE ci.cart_id = %s
        """,
        (cart_id,),
    )
    row = cur.fetchone() or {}
    return {"items_count": int(row.get("items_count") or 0), "total": float(row.get("total") or 0.0)}


# -----------------------
# Cart
# -----------------------
@shop_bp.get("/api/cart/summary")
def cart_summary():
    gate = _require_buyer_api()
    if gate:
        return gate

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (_, cur):
        if not _table_exists(cur, "carts") or not _table_exists(cur, "cart_items"):
            return jsonify({"success": False, "error": "Cart tables missing. Run SQL migration."}), 500

        cart_id = _get_open_cart_id(cur, user_id, sk)
        if not cart_id:
            return jsonify({"success": True, "items_count": 0, "total": 0.0}), 200

        return jsonify({"success": True, **_cart_summary(cur, cart_id)}), 200


@shop_bp.get("/api/cart")
def cart_get():
    gate = _require_buyer_api()
    if gate:
        return gate

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (_, cur):
        cart_id = _get_open_cart_id(cur, user_id, sk)
        if not cart_id:
            return jsonify({"success": True, "items": [], "items_count": 0, "total": 0.0}), 200

        cur.execute(
            """
            SELECT
              ci.product_id,
              ci.quantity,
              p.name,
              p.category,
              p.price,
              p.image_url,
              p.stock_qty,
              (ci.quantity * p.price) AS subtotal
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            WHERE ci.cart_id = %s
            ORDER BY ci.updated_at DESC, ci.id DESC
            """,
            (cart_id,),
        )
        items = cur.fetchall() or []
        return jsonify({"success": True, "items": items, **_cart_summary(cur, cart_id)}), 200


@shop_bp.post("/api/cart/add")
def cart_add():
    gate = _require_buyer_api()
    if gate:
        return gate

    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    qty = payload.get("qty", 1)

    try:
        product_id = int(product_id)
        qty = int(qty)
    except Exception:
        return jsonify({"success": False, "error": "product_id and qty must be integers"}), 400

    if qty < 1:
        return jsonify({"success": False, "error": "qty must be >= 1"}), 400

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (conn, cur):
        cur.execute("SELECT id, stock_qty FROM products WHERE id=%s", (product_id,))
        p = cur.fetchone()
        if not p:
            return jsonify({"success": False, "error": "Product not found"}), 404

        stock = int(p.get("stock_qty") or 0)
        if stock <= 0:
            return jsonify({"success": False, "error": "Out of stock"}), 400

        cart_id = _get_or_create_open_cart(cur, user_id, sk)

        cur.execute(
            "SELECT quantity FROM cart_items WHERE cart_id=%s AND product_id=%s",
            (cart_id, product_id),
        )
        row = cur.fetchone()
        current_qty = int(row.get("quantity") or 0) if row else 0
        new_qty = current_qty + qty

        if new_qty > stock:
            return jsonify({"success": False, "error": f"Insufficient stock. Available: {stock}"}), 400

        cur.execute(
            """
            INSERT INTO cart_items (cart_id, product_id, quantity)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE quantity = VALUES(quantity), updated_at = CURRENT_TIMESTAMP
            """,
            (cart_id, product_id, new_qty),
        )

        conn.commit()
        return jsonify({"success": True, "cart_id": cart_id, **_cart_summary(cur, cart_id)}), 200


@shop_bp.post("/api/cart/update")
def cart_update():
    gate = _require_buyer_api()
    if gate:
        return gate

    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    qty = payload.get("qty")

    try:
        product_id = int(product_id)
        qty = int(qty)
    except Exception:
        return jsonify({"success": False, "error": "product_id and qty must be integers"}), 400

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (conn, cur):
        cart_id = _get_open_cart_id(cur, user_id, sk)
        if not cart_id:
            return jsonify({"success": True, "items_count": 0, "total": 0.0}), 200

        if qty <= 0:
            cur.execute("DELETE FROM cart_items WHERE cart_id=%s AND product_id=%s", (cart_id, product_id))
            conn.commit()
            return jsonify({"success": True, **_cart_summary(cur, cart_id)}), 200

        cur.execute("SELECT stock_qty FROM products WHERE id=%s", (product_id,))
        p = cur.fetchone()
        if not p:
            return jsonify({"success": False, "error": "Product not found"}), 404

        stock = int(p.get("stock_qty") or 0)
        if qty > stock:
            return jsonify({"success": False, "error": f"Insufficient stock. Available: {stock}"}), 400

        cur.execute(
            "UPDATE cart_items SET quantity=%s, updated_at=CURRENT_TIMESTAMP WHERE cart_id=%s AND product_id=%s",
            (qty, cart_id, product_id),
        )
        conn.commit()
        return jsonify({"success": True, **_cart_summary(cur, cart_id)}), 200


@shop_bp.post("/api/cart/remove")
def cart_remove():
    gate = _require_buyer_api()
    if gate:
        return gate

    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")

    try:
        product_id = int(product_id)
    except Exception:
        return jsonify({"success": False, "error": "product_id must be integer"}), 400

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (conn, cur):
        cart_id = _get_open_cart_id(cur, user_id, sk)
        if not cart_id:
            return jsonify({"success": True, "items_count": 0, "total": 0.0}), 200

        cur.execute("DELETE FROM cart_items WHERE cart_id=%s AND product_id=%s", (cart_id, product_id))
        conn.commit()
        return jsonify({"success": True, **_cart_summary(cur, cart_id)}), 200


# -----------------------
# Wishlist
# -----------------------
@shop_bp.get("/api/wishlist/summary")
def wishlist_summary():
    gate = _require_buyer_api()
    if gate:
        return gate

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (_, cur):
        if not _table_exists(cur, "wishlist_items"):
            return jsonify({"success": False, "error": "Wishlist tables missing. Run SQL migration."}), 500

        if user_id is not None and user_id != -1:
            cur.execute("SELECT COUNT(*) AS c FROM wishlist_items WHERE user_id=%s", (user_id,))
        else:
            cur.execute("SELECT COUNT(*) AS c FROM wishlist_items WHERE session_key=%s", (sk,))
        row = cur.fetchone() or {}
        return jsonify({"success": True, "count": int(row.get("c") or 0)}), 200


@shop_bp.get("/api/wishlist")
def wishlist_get():
    gate = _require_buyer_api()
    if gate:
        return gate

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (_, cur):
        if user_id is not None and user_id != -1:
            cur.execute(
                """
                SELECT p.id AS product_id, p.name, p.category, p.price, p.image_url, p.stock_qty
                FROM wishlist_items w
                JOIN products p ON p.id = w.product_id
                WHERE w.user_id = %s
                ORDER BY w.created_at DESC
                """,
                (user_id,),
            )
        else:
            cur.execute(
                """
                SELECT p.id AS product_id, p.name, p.category, p.price, p.image_url, p.stock_qty
                FROM wishlist_items w
                JOIN products p ON p.id = w.product_id
                WHERE w.session_key = %s
                ORDER BY w.created_at DESC
                """,
                (sk,),
            )
        rows = cur.fetchall() or []
        ids = [int(r.get("product_id")) for r in rows]
        return jsonify({"success": True, "items": rows, "ids": ids}), 200


@shop_bp.post("/api/wishlist/toggle")
def wishlist_toggle():
    gate = _require_buyer_api()
    if gate:
        return gate

    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    try:
        product_id = int(product_id)
    except Exception:
        return jsonify({"success": False, "error": "product_id must be integer"}), 400

    user_id = session.get("user_id")
    sk = _session_key()

    with db_cursor(dictionary=True) as (conn, cur):
        cur.execute("SELECT id FROM products WHERE id=%s", (product_id,))
        if not cur.fetchone():
            return jsonify({"success": False, "error": "Product not found"}), 404

        if user_id is not None and user_id != -1:
            cur.execute(
                "SELECT id FROM wishlist_items WHERE user_id=%s AND product_id=%s LIMIT 1",
                (user_id, product_id),
            )
        else:
            cur.execute(
                "SELECT id FROM wishlist_items WHERE session_key=%s AND product_id=%s LIMIT 1",
                (sk, product_id),
            )

        row = cur.fetchone()
        if row:
            cur.execute("DELETE FROM wishlist_items WHERE id=%s", (row["id"],))
            conn.commit()
            in_wishlist = False
        else:
            cur.execute(
                "INSERT INTO wishlist_items (user_id, session_key, product_id) VALUES (%s, %s, %s)",
                (None if user_id == -1 else user_id, sk, product_id),
            )
            conn.commit()
            in_wishlist = True

        # Count
        if user_id is not None and user_id != -1:
            cur.execute("SELECT COUNT(*) AS c FROM wishlist_items WHERE user_id=%s", (user_id,))
        else:
            cur.execute("SELECT COUNT(*) AS c FROM wishlist_items WHERE session_key=%s", (sk,))
        c = int((cur.fetchone() or {}).get("c") or 0)

    return jsonify({"success": True, "in_wishlist": in_wishlist, "count": c}), 200


# -----------------------
# Checkout
# -----------------------
@shop_bp.post("/api/checkout")
def checkout():
    gate = _require_buyer_api()
    if gate:
        return gate

    user_id = session.get("user_id")
    sk = _session_key()
    customer_name = (session.get("full_name") or session.get("username") or "Guest").strip()

    with db_cursor(dictionary=True) as (conn, cur):
        cart_id = _get_open_cart_id(cur, user_id, sk)
        if not cart_id:
            return jsonify({"success": False, "error": "Cart is empty"}), 400

        cur.execute(
            """
            SELECT ci.product_id, ci.quantity, p.price
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            WHERE ci.cart_id = %s
            """,
            (cart_id,),
        )
        items = cur.fetchall() or []
        if not items:
            return jsonify({"success": False, "error": "Cart is empty"}), 400

        total_amount = 0.0
        for it in items:
            total_amount += int(it.get("quantity") or 0) * float(it.get("price") or 0)

        order_id = f"ORD-{int(time.time()*1000)}-{secrets.token_hex(2)}"
        session_id = f"sess-{sk[:12]}"

        cur.execute(
            """
            INSERT INTO orders (order_id, session_id, customer_name, total_amount, status)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (order_id, session_id, customer_name, total_amount, "paid"),
        )
        order_db_id = int(getattr(cur, "lastrowid", 0) or 0)

        for it in items:
            product_id = int(it.get("product_id"))
            qty = int(it.get("quantity") or 0)
            price = float(it.get("price") or 0)

            # Atomic stock decrement
            cur.execute(
                """
                UPDATE products
                SET stock_qty = stock_qty - %s
                WHERE id=%s AND stock_qty >= %s
                """,
                (qty, product_id, qty),
            )
            if cur.rowcount != 1:
                conn.rollback()
                return jsonify({"success": False, "error": f"Insufficient stock for product {product_id}"}), 400

            cur.execute(
                """
                INSERT INTO order_items (order_db_id, product_id, quantity, unit_price)
                VALUES (%s, %s, %s, %s)
                """,
                (order_db_id, product_id, qty, price),
            )

        cur.execute("UPDATE carts SET status='checked_out' WHERE id=%s", (cart_id,))
        conn.commit()

    return jsonify({"success": True, "order_id": order_id, "total_amount": total_amount}), 200