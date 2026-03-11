from flask import Blueprint, jsonify

health_bp = Blueprint("health_bp", __name__)


@health_bp.get("/api/health")
def health():
    return jsonify({"success": True, "status": "ok"}), 200
