from pathlib import Path
import os
from flask import Flask


def _load_env_if_present(base_dir: Path) -> None:
    """Load environment variables from .env if python-dotenv is installed."""
    env_path = base_dir.parent / ".env"  # rla_api/.env
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv  # type: ignore

        load_dotenv(env_path)
    except Exception:
        pass


def create_app() -> Flask:
    base_dir = Path(__file__).resolve().parent  # .../app

    # Load .env if available
    _load_env_if_present(base_dir)

    # Import blueprints INSIDE factory to avoid circular imports
    from app.routes import (
        pages_bp,
        api_bp,
        hero_bp,
        products_bp,
        orders_bp,
        events_bp,
        shop_bp,  # <-- your new cart/wishlist/checkout blueprint
    )

    static_folder = "static" if (base_dir / "static").exists() else "routes/static"
    template_folder = (
        "templates" if (base_dir / "templates").exists() else "routes/templates"
    )

    app = Flask(__name__, static_folder=static_folder, template_folder=template_folder)

    # Required for sessions / flash / login
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-change-me-now")

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    # ✅ Register blueprints HERE (app exists here)
    for bp in (pages_bp, api_bp, hero_bp, products_bp, orders_bp, events_bp, shop_bp):
        app.register_blueprint(bp)

    return app
