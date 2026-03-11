from flask import Blueprint, jsonify

hero_bp = Blueprint("hero_bp", __name__)


@hero_bp.get("/api/hero")
def get_hero():
    return (
        jsonify(
            {
                "success": True,
                "data": {
                    "title": "RLA Shop - Product Catalog",
                    "subtitle": "Flask + MySQL API",
                },
            }
        ),
        200,
    )
