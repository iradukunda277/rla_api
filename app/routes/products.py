from __future__ import annotations

from decimal import Decimal
from flask import Blueprint, jsonify, request

from app.db import db_cursor

products_bp = Blueprint("products_bp", __name__)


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


@products_bp.get("/api/products")
def get_products():
    page = _int_arg("page", 1, 1, 10_000_000)
    limit = _int_arg("limit", 10, 1, 100)
    offset = (page - 1) * limit

    q = (request.args.get("q") or request.args.get("search") or "").strip()
    category = (request.args.get("category") or "").strip()
    sort = (request.args.get("sort") or "newest").strip().lower()

    # Whitelist sorting to prevent SQL injection
    sort_map = {
        "newest": "created_at DESC",
        "oldest": "created_at ASC",
        "price_asc": "price ASC",
        "price_desc": "price DESC",
        "name_asc": "name ASC",
        "name_desc": "name DESC",
    }
    order_sql = sort_map.get(sort, sort_map["newest"])

    where_parts = []
    params: list = []

    if q:
        where_parts.append("(name LIKE %s OR category LIKE %s)")
        like = f"%{q}%"
        params.extend([like, like])

    if category:
        where_parts.append("category = %s")
        params.append(category)

    where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""

    with db_cursor(dictionary=True) as (_, cur):
        cur.execute(f"SELECT COUNT(*) AS total FROM products{where_sql}", tuple(params))
        total_row = cur.fetchone() or {"total": 0}
        total = int(total_row["total"])

        cur.execute(
            f"""
            SELECT
              id,
              name,
              category,
              price,
              created_at
            FROM products
            {where_sql}
            ORDER BY {order_sql}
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
