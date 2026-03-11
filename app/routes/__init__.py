from .pages import pages_bp
from .api import api_bp
from .hero import hero_bp
from .products import products_bp
from .orders import orders_bp
from .events import events_bp
from .shop import shop_bp  # <-- IMPORTANT: your new endpoints

__all__ = [
    "pages_bp",
    "api_bp",
    "hero_bp",
    "products_bp",
    "orders_bp",
    "events_bp",
    "shop_bp",
]
