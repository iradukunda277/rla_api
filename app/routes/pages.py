import math
from datetime import date, timedelta
from functools import wraps
from secrets import token_hex

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from app.db import get_db_connection

pages_bp = Blueprint("pages", __name__)

DEMO_USERS = {
    "buyer": {"password": "buyer123", "role": "buyer", "full_name": "Guest Buyer"},
    "seller": {
        "password": "seller123",
        "role": "seller",
        "full_name": "Seller Account",
    },
    "admin": {"password": "admin123", "role": "admin", "full_name": "Administrator"},
}


# -----------------------
# Helpers
# -----------------------
def is_logged_in() -> bool:
    return session.get("user_id") is not None


def _is_safe_next(nxt: str) -> bool:
    return (
        isinstance(nxt, str)
        and nxt.startswith("/")
        and not nxt.startswith("//")
        and "://" not in nxt
    )


def role_required(*allowed_roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not is_logged_in():
                return redirect(url_for("pages.login", next=request.path))

            role = (session.get("role") or "").lower()
            if not role:
                return redirect(url_for("pages.login", next=request.path))

            if allowed_roles and role not in allowed_roles:
                abort(403)

            return fn(*args, **kwargs)

        return wrapper

    return decorator


def _password_ok(stored: str, plain: str) -> bool:
    if not stored:
        return False
    if stored == plain:  # demo/legacy
        return True
    try:
        return check_password_hash(stored, plain)
    except Exception:
        return False


def _fetch_all(sql: str, params=()):
    conn = cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchall() or []
    except Exception:
        return []
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


def _fetch_one(sql: str, params=()):
    conn = cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchone()
    except Exception:
        return None
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


def _scalar(sql: str, params=(), default=0):
    row = _fetch_one(sql, params)
    if not row:
        return default
    val = next(iter(row.values()), default)
    return default if val is None else val


def _session_key() -> str:
    """Same session key used by shop.py (/api/checkout sets session_id = 'sess-' + key[:12])."""
    key = session.get("session_key")
    if not key:
        key = token_hex(16)
        session["session_key"] = key
    return key


# -----------------------
# Data loaders
# -----------------------
def _load_products(page=1, limit=12):
    offset = (page - 1) * limit
    rows = _fetch_all(
        """
        SELECT id, name, category, price, image_url, created_at
        FROM products
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (limit, offset),
    )
    out = []
    for r in rows:
        out.append(
            {
                "id": r.get("id"),
                "name": r.get("name") or "Unnamed product",
                "category": r.get("category") or "general",
                "price": float(r.get("price") or 0),
                "created_at": r.get("created_at"),
                "image": r.get("image_url") or "/static/img/product-placeholder.jpg",
            }
        )
    return out


def _load_orders(limit=200):
    rows = _fetch_all(
        """
        SELECT id, order_id, customer_name, total_amount, status, created_at
        FROM orders
        ORDER BY created_at DESC, id DESC
        LIMIT %s
        """,
        (limit,),
    )
    out = []
    for r in rows:
        out.append(
            {
                "id": r.get("order_id") or r.get("id"),
                "customer": r.get("customer_name") or "Guest",
                "date": str((r.get("created_at") or "")).split(" ")[0],
                "total_amount": float(r.get("total_amount") or 0),
                "status": (r.get("status") or "pending").upper(),
            }
        )
    return out


def _load_customers(limit=200):
    rows = _fetch_all(
        """
        SELECT user_id AS id, username, full_name, email, role
        FROM users
        ORDER BY user_id DESC
        LIMIT %s
        """,
        (limit,),
    )
    out = []
    for r in rows:
        out.append(
            {
                "id": r.get("id"),
                "username": r.get("username") or "n/a",
                "full_name": r.get("full_name") or "N/A",
                "email": r.get("email") or "N/A",
                "role": (r.get("role") or "buyer").lower(),
            }
        )
    return out


def _dashboard_stats():
    revenue = float(
        _scalar("SELECT COALESCE(SUM(total_amount), 0) AS v FROM orders", default=0)
    )

    # Active = pending/paid/processing/shipped
    active_statuses = ("pending", "paid", "processing", "shipped")
    orders = int(
        _scalar(
            """
            SELECT COUNT(*) AS v
            FROM orders
            WHERE LOWER(status) IN (%s,%s,%s,%s)
            """,
            active_statuses,
            default=0,
        )
    )

    customers = int(_scalar("SELECT COUNT(*) AS v FROM users", default=0))
    breakdown_rows = _fetch_all(
        "SELECT UPPER(status) AS status, COUNT(*) AS total FROM orders GROUP BY status"
    )
    breakdown = [
        {"status": r.get("status", "UNKNOWN"), "total": int(r.get("total") or 0)}
        for r in breakdown_rows
    ]
    return {
        "revenue": revenue,
        "orders": orders,
        "customers": customers,
        "breakdown": breakdown,
    }


def _revenue_series_last_days(days: int = 7):
    start = date.today() - timedelta(days=days - 1)

    rows = _fetch_all(
        """
        SELECT DATE(created_at) AS d, COALESCE(SUM(total_amount), 0) AS total
        FROM orders
        WHERE created_at >= %s
        GROUP BY DATE(created_at)
        ORDER BY d ASC
        """,
        (start,),
    )

    by_day = {str(r.get("d")): float(r.get("total") or 0) for r in rows}
    labels, values = [], []
    for i in range(days):
        d = start + timedelta(days=i)
        labels.append(d.strftime("%a"))
        values.append(by_day.get(str(d), 0.0))

    return labels, values


def _parse_top_range() -> int:
    raw = (request.args.get("top_range") or "30").strip()
    try:
        v = int(raw)
    except ValueError:
        v = 30
    return v if v in (7, 30) else 30


def _seller_insights(days: int = 30, limit: int = 5):
    has_items = (
        int(
            _scalar(
                """
        SELECT COUNT(*) AS v FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='order_items'
        """,
                default=0,
            )
        )
        > 0
    )

    has_stock = (
        int(
            _scalar(
                """
        SELECT COUNT(*) AS v FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='products' AND COLUMN_NAME='stock_qty'
        """,
                default=0,
            )
        )
        > 0
    )

    has_reorder = (
        int(
            _scalar(
                """
        SELECT COUNT(*) AS v FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME='products' AND COLUMN_NAME='reorder_level'
        """,
                default=0,
            )
        )
        > 0
    )

    data = {
        "has_order_items": has_items,
        "has_stock": has_stock,
        "top_selling": [],
        "low_stock": [],
    }

    if has_stock:
        if has_reorder:
            low = _fetch_all(
                """
                SELECT id, name, category, stock_qty, reorder_level
                FROM products
                WHERE stock_qty <= reorder_level
                ORDER BY stock_qty ASC, id ASC
                LIMIT %s
                """,
                (limit,),
            )
        else:
            low = _fetch_all(
                """
                SELECT id, name, category, stock_qty
                FROM products
                WHERE stock_qty <= %s
                ORDER BY stock_qty ASC, id ASC
                LIMIT %s
                """,
                (5, limit),
            )

        data["low_stock"] = [
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "category": r.get("category"),
                "stock_qty": int(r.get("stock_qty") or 0),
                "reorder_level": (
                    int(r.get("reorder_level") or 0) if has_reorder else None
                ),
            }
            for r in low
        ]

    if has_items:
        since = date.today() - timedelta(days=days)
        top = _fetch_all(
            """
            SELECT
              p.id, p.name, p.category,
              COALESCE(SUM(oi.quantity), 0) AS units_sold,
              COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS revenue
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_db_id
            JOIN products p ON p.id = oi.product_id
            WHERE o.created_at >= %s
            GROUP BY p.id, p.name, p.category
            ORDER BY units_sold DESC, revenue DESC
            LIMIT %s
            """,
            (since, limit),
        )

        data["top_selling"] = [
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "category": r.get("category"),
                "units_sold": int(r.get("units_sold") or 0),
                "revenue": float(r.get("revenue") or 0),
            }
            for r in top
        ]

    return data


def _load_my_orders(limit: int = 200):
    sk = _session_key()
    session_id = f"sess-{sk[:12]}"
    rows = _fetch_all(
        """
        SELECT order_id, total_amount, status, created_at
        FROM orders
        WHERE session_id = %s
        ORDER BY created_at DESC
        LIMIT %s
        """,
        (session_id, limit),
    )
    return [
        {
            "order_id": r.get("order_id"),
            "total_amount": float(r.get("total_amount") or 0),
            "status": (r.get("status") or "pending").upper(),
            "created_at": r.get("created_at"),
        }
        for r in rows
    ]


# -----------------------
# Routes
# -----------------------
@pages_bp.route("/")
def home():
    # ✅ Always show landing first when NOT logged in
    if session.get("user_id") is None:
        featured_products = _load_products(page=1, limit=8)
        return render_template("landing.html", featured_products=featured_products)

    role = (session.get("role") or "buyer").lower()
    if role in ("seller", "admin"):
        return redirect(url_for("pages.dashboard"))
    return redirect(url_for("pages.catalog"))


@pages_bp.route("/catalog")
def catalog():
    if not is_logged_in():
        return redirect(url_for("pages.login", next=request.path))

    page = int(request.args.get("page", 1))
    limit = int(request.args.get("limit", 12))
    products = _load_products(page=page, limit=limit)

    total_rows = int(
        _scalar("SELECT COUNT(*) AS v FROM products", default=len(products))
    )
    total_pages = max(1, math.ceil(total_rows / limit)) if limit > 0 else 1

    return render_template(
        "catalog.html",
        products=products,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


@pages_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    identifier = (request.form.get("identifier") or "").strip()
    password = request.form.get("password") or ""

    user = _fetch_one(
        """
        SELECT user_id AS id, username, full_name, email, role, password_hash, password
        FROM users
        WHERE username = %s OR email = %s
        LIMIT 1
        """,
        (identifier, identifier),
    )

    if user:
        stored = user.get("password_hash") or user.get("password") or ""
        if _password_ok(stored, password):
            session["user_id"] = user.get("id")
            session["username"] = user.get("username") or identifier
            session["full_name"] = (
                user.get("full_name") or user.get("username") or "User"
            )
            session["role"] = (user.get("role") or "buyer").lower()

            nxt = request.args.get("next")
            if nxt and _is_safe_next(nxt):
                return redirect(nxt)

            return redirect(
                url_for(
                    "pages.dashboard"
                    if session["role"] in ("admin", "seller")
                    else "pages.catalog"
                )
            )

    demo = DEMO_USERS.get(identifier.lower())
    if demo and demo["password"] == password:
        session["user_id"] = -1
        session["username"] = identifier.lower()
        session["full_name"] = demo["full_name"]
        session["role"] = demo["role"]

        nxt = request.args.get("next")
        if nxt and _is_safe_next(nxt):
            if demo["role"] == "buyer" and nxt.startswith("/admin"):
                return redirect(url_for("pages.catalog"))
            return redirect(nxt)

        return redirect(
            url_for(
                "pages.dashboard"
                if demo["role"] in ("admin", "seller")
                else "pages.catalog"
            )
        )

    flash("Invalid login credentials.", "error")
    return redirect(url_for("pages.login"))


@pages_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("pages.home"))


# ✅ THESE TWO ROUTES FIX url_for('pages.cart') / url_for('pages.wishlist')
@pages_bp.get("/cart")
@role_required("buyer")
def cart():
    return render_template("cart.html")


@pages_bp.get("/wishlist")
@role_required("buyer")
def wishlist():
    return render_template("wishlist.html")


@pages_bp.get("/my-orders")
@role_required("buyer")
def my_orders():
    orders = _load_my_orders(limit=250)
    return render_template("my_orders.html", orders=orders)


@pages_bp.get("/order-success/<order_id>")
@role_required("buyer")
def order_success(order_id: str):
    order = _fetch_one(
        """
        SELECT order_id, customer_name, total_amount, status, created_at
        FROM orders
        WHERE order_id = %s
        LIMIT 1
        """,
        (order_id,),
    )
    if not order:
        abort(404)

    items = _fetch_all(
        """
    SELECT p.name,
           oi.quantity,
           oi.unit_price,
           (oi.quantity * oi.unit_price) AS subtotal
    FROM order_items oi
    JOIN orders o ON o.id = oi.order_db_id
    JOIN products p ON p.id = oi.product_id
    WHERE o.order_id = %s
    ORDER BY oi.id ASC
    """,
        (order_id,),
    )
    return render_template("order_success.html", order=order, items=items)


# -------- Admin/Seller --------
@pages_bp.get("/admin/orders/<order_id>")
@role_required("admin", "seller")
def admin_order_detail(order_id: str):
    order = _fetch_one(
        """
        SELECT id, order_id, session_id, customer_name, total_amount, status, created_at
        FROM orders
        WHERE order_id = %s
        LIMIT 1
        """,
        (order_id,),
    )
    if not order:
        abort(404)

    items = _fetch_all(
        """
        SELECT p.name, p.category, oi.quantity, oi.unit_price,
               (oi.quantity * oi.unit_price) AS subtotal
        FROM order_items oi
        JOIN orders o ON o.id = oi.order_db_id
        JOIN products p ON p.id = oi.product_id
        WHERE o.order_id = %s
        ORDER BY oi.id ASC
        """,
        (order_id,),
    )
    return render_template("admin_order_detail.html", order=order, items=items)


@pages_bp.route("/admin")
@role_required("admin", "seller")
def admin_root():
    return redirect(url_for("pages.dashboard"))


@pages_bp.route("/dashboard")
@role_required("admin", "seller")
def dashboard():
    stats = _dashboard_stats()
    chart_labels, chart_values = _revenue_series_last_days(days=7)

    top_range = _parse_top_range()
    seller_insights = _seller_insights(days=top_range, limit=5)

    return render_template(
        "dashboard.html",
        stats=stats,
        chart_labels=chart_labels,
        chart_values=chart_values,
        chart_series_name="Revenue ($)",
        seller_insights=seller_insights,
        top_range=top_range,
    )


@pages_bp.route("/admin/orders")
@role_required("admin", "seller")
def admin_orders():
    orders = _load_orders(limit=300)
    return render_template("admin_orders.html", orders=orders)


@pages_bp.route("/admin/products")
@role_required("admin", "seller")
def admin_products():
    products = _load_products(page=1, limit=300)
    return render_template("admin_products.html", products=products)


@pages_bp.route("/admin/customers")
@role_required("admin", "seller")
def admin_customers():
    customers = _load_customers(limit=300)
    return render_template("admin_customers.html", customers=customers)
