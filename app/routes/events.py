from __future__ import annotations

import json
import time
import secrets
from flask import Blueprint, jsonify, request

from app.db import db_cursor

events_bp = Blueprint("events_bp", __name__)


def _int_arg(name: str, default: int, min_v: int, max_v: int) -> int:
    raw = request.args.get(name, default)
    try:
        val = int(raw)
    except (TypeError, ValueError):
        val = default
    return max(min(val, max_v), min_v)


@events_bp.get("/api/events")
def get_events():
    page = _int_arg("page", 1, 1, 10_000_000)
    limit = _int_arg("limit", 10, 1, 100)
    offset = (page - 1) * limit

    session_id = (request.args.get("session_id") or "").strip()
    event_type = (request.args.get("event_type") or "").strip()

    where_parts = []
    params: list = []

    if session_id:
        where_parts.append("session_id = %s")
        params.append(session_id)

    if event_type:
        where_parts.append("event_type = %s")
        params.append(event_type)

    where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""

    with db_cursor(dictionary=True) as (_, cur):
        cur.execute(f"SELECT COUNT(*) AS total FROM events{where_sql}", tuple(params))
        total_row = cur.fetchone() or {"total": 0}
        total = int(total_row["total"])

        cur.execute(
            f"""
            SELECT
              id,
              session_id,
              event_type,
              metadata,
              created_at
            FROM events
            {where_sql}
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            tuple(params + [limit, offset]),
        )
        rows = cur.fetchall() or []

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


@events_bp.post("/api/events")
def create_event():
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"success": False, "error": "JSON body must be an object."}), 400

    # Accept aliases
    event_type = payload.get("event_type") or payload.get("type") or "unknown"
    metadata = payload.get("metadata") or payload.get("event_data")

    session_id = payload.get("session_id")
    if not session_id:
        session_id = f"sess-{int(time.time()*1000)}-{secrets.token_hex(2)}"

    # Ensure metadata is JSON string (MySQL JSON column)
    if metadata is None:
        metadata_json = None
    else:
        try:
            metadata_json = json.dumps(metadata, ensure_ascii=False)
        except TypeError:
            metadata_json = json.dumps(
                {"note": "metadata not serializable"}, ensure_ascii=False
            )

    with db_cursor(dictionary=False) as (conn, cur):
        try:
            cur.execute(
                """
                INSERT INTO events (session_id, event_type, metadata)
                VALUES (%s, %s, %s)
                """,
                (session_id, event_type, metadata_json),
            )
            conn.commit()
            new_id = getattr(cur, "lastrowid", None)
        except Exception as e:
            conn.rollback()
            return jsonify({"success": False, "error": str(e)}), 500

    return jsonify({"success": True, "id": new_id}), 201