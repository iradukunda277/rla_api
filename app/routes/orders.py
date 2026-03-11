from __future__ import annotations

import secrets
import time
from decimal import Decimal
from flask import Blueprint, jsonify, request

from app.db import db_cursor

orders_bp = Blueprint("orders_bp", __name__)


def _int_arg(name: str, default: int, min_v: int, max_v: int) -> int:
    raw = request.args.get(name, default)
    try:
        val = int(raw)
    except (TypeError, ValueError):
        val = default
    return max(min(val, max_v), min_v)


def _normalize_decimals(rows: list[dict]) -> list[dict]:
    for r in rows:
        for k, v in list(r.items()):
            if isinstance(v, Decimal):
                r[k] = float(v)
    return rows


def _table_exists(cur, table_name: str) -> bool:
    cur.execute(
        """
        SELECT COUNT(*)
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
        """,
        (table_name,),
    )
    return int((cur.fetchone() or [0])[0]) > 0


def _column_exists(cur, table_name: str, col_name: str) -> bool:
    cur.execute(
        """
        SELECT COUNT(*)
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND COLUMN_NAME = %s
        """,
        (table_name, col_name),
    )
    return int((cur.fetchone() or [0])[0]) > 0


def _detect_stock_column(cur) -> str | None:
    # Your DB screenshot shows stock_qty, but this protects you if renamed later.
    if _column_exists(cur, "products", "stock_qty"):
        return "stock_qty"
    if _column_exists(cur, "products", "stock_qty"):
        return "stock_qty"
    return None


@orders_bp.get("/api/orders")
def get_orders():
    page = _int_arg("page", 1, 1, 10_000_000)
    limit = _int_arg("limit", 10, 1, 100)
    offset = (page - 1) * limit

    status = (request.args.get("status") or "").strip()
    session_id = (request.args.get("session_id") or "").strip()

    where_parts = []
    params: list = []

    if status:
        where_parts.append("status = %s")
        params.append(status)

    if session_id:
        where_parts.append("session_id = %s")
        params.append(session_id)

    where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""

    with db_cursor(dictionary=True) as (_, cur):
        cur.execute(f"SELECT COUNT(*) AS total FROM orders{where_sql}", tuple(params))
        total = int((cur.fetchone() or {"total": 0}).get("total", 0))

        cur.execute(
            f"""
            SELECT
              id,
              order_id,
              session_id,
              customer_name,
              total_amount,
              status,
              created_at
            FROM orders
            {where_sql}
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            tuple(params + [limit, offset]),
        )
        rows = cur.fetchall() or []

    rows = _normalize_decimals(rows)

    return (
        jsonify(
            {
                "success": True,
                "data": rows,
                "page": page,
                "limit": limit,
                "total": total,
            }
        ),
        200,
    )


@orders_bp.post("/api/orders")
def create_order():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON body must be an object."}), 400

    customer_name = payload.get("customer_name") or payload.get("customer") or "Guest"
    status = (payload.get("status") or "pending").strip()

    session_id = payload.get("session_id")
    if not session_id:
        session_id = f"sess-{int(time.time()*1000)}-{secrets.token_hex(2)}"

    order_id = payload.get("order_id")
    if not order_id:
        order_id = f"ORD-{int(time.time()*1000)}-{secrets.token_hex(2)}"

    items = payload.get("items") or payload.get("order_items") or []
    if items and not isinstance(items, list):
        return jsonify({"success": False, "error": "items must be a list."}), 400

    with db_cursor(dictionary=False) as (conn, cur):
        try:
            # Require line-items table if items are provided
            if items and not _table_exists(cur, "order_items"):
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "order_items table missing. Run SQL migration first.",
                        }
                    ),
                    400,
                )

            stock_col = _detect_stock_column(cur)  # usually "stock_qty" in your DB
            computed_total = 0.0
            normalized_items: list[tuple[int, int, float]] = []

            # Validate items + compute total (price comes from DB if missing)
            for it in items:
                if not isinstance(it, dict):
                    return (
                        jsonify(
                            {"success": False, "error": "Each item must be an object."}
                        ),
                        400,
                    )

                product_id = it.get("product_id") or it.get("id")
                qty = it.get("quantity") or it.get("qty") or 1
                unit_price = it.get("unit_price") or it.get("price")

                try:
                    product_id = int(product_id)
                    qty = int(qty)
                except (TypeError, ValueError):
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": "product_id and quantity must be integers.",
                            }
                        ),
                        400,
                    )

                if qty < 1:
                    return (
                        jsonify({"success": False, "error": "quantity must be >= 1."}),
                        400,
                    )

                cur.execute("SELECT price FROM products WHERE id=%s", (product_id,))
                row = cur.fetchone()
                if not row:
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": f"Product {product_id} not found.",
                            }
                        ),
                        404,
                    )

                db_price = row[0]
                if unit_price is None:
                    unit_price = db_price

                try:
                    unit_price = float(unit_price)
                except (TypeError, ValueError):
                    return (
                        jsonify(
                            {"success": False, "error": "unit_price must be a number."}
                        ),
                        400,
                    )

                computed_total += qty * unit_price
                normalized_items.append((product_id, qty, unit_price))

            # Total handling
            if normalized_items:
                total_amount = computed_total
            else:
                total_amount = payload.get("total_amount")
                if total_amount is None:
                    total_amount = payload.get("total", 0)
                try:
                    total_amount = float(total_amount)
                except (TypeError, ValueError):
                    return (
                        jsonify(
                            {
                                "success": False,
                                "error": "total_amount must be a number.",
                            }
                        ),
                        400,
                    )

            # Create order
            cur.execute(
                """
                INSERT INTO orders (order_id, session_id, customer_name, total_amount, status)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (order_id, session_id, customer_name, total_amount, status),
            )
            order_db_id = getattr(cur, "lastrowid", None)

            # Insert items + atomic stock decrement (prevents negative stock)
            if normalized_items:
                for product_id, qty, unit_price in normalized_items:
                    if stock_col:
                        # safe column name from whitelist
                        cur.execute(
                            f"""
                            UPDATE products
                            SET {stock_col} = {stock_col} - %s
                            WHERE id=%s AND {stock_col} >= %s
                            """,
                            (qty, product_id, qty),
                        )
                        if cur.rowcount != 1:
                            raise Exception(
                                f"Insufficient stock for product {product_id}."
                            )

                    cur.execute(
                        """
                        INSERT INTO order_items (order_db_id, product_id, quantity, unit_price)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (order_db_id, product_id, qty, unit_price),
                    )

            conn.commit()

        except Exception as e:
            conn.rollback()
            msg = str(e)
            if "Duplicate" in msg or "1062" in msg:
                return (
                    jsonify(
                        {
                            "success": False,
                            "error": "Duplicate order_id. Use a unique order_id.",
                        }
                    ),
                    409,
                )
            return jsonify({"success": False, "error": msg}), 500

    return (
        jsonify(
            {
                "success": True,
                "order_id": order_id,
                "db_id": order_db_id,
                "items_count": len(items),
            }
        ),
        201,
    )

from flask import session
# (keep your existing imports)

@orders_bp.post("/api/orders/<order_id>/status")
def update_order_status(order_id):
    # Only admin/seller can update
    role = (session.get("role") or "").lower()
    if role not in ("admin", "seller"):
        return jsonify({"success": False, "error": "Forbidden"}), 403

    payload = request.get_json(silent=True) or {}
    new_status = (payload.get("status") or "").strip().lower()

    allowed = {"paid", "processing", "shipped", "delivered", "cancelled", "pending"}
    if new_status not in allowed:
        return jsonify({"success": False, "error": "Invalid status"}), 400

    with db_cursor(dictionary=False) as (conn, cur):
        cur.execute(
            "UPDATE orders SET status=%s WHERE order_id=%s",
            (new_status, order_id),
        )
        conn.commit()

    return jsonify({"success": True, "order_id": order_id, "status": new_status}), 200