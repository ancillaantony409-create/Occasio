from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from db import get_connection

org_manage_bp = Blueprint("org_manage", __name__)

CATEGORIES = ["catering", "photography", "decoration"]
OPEN_STATUSES = ("pending", "clarification_requested", "accepted", "quoted", "confirmed")


def _org_id(cursor, user_id):
    cursor.execute("SELECT organization_id FROM organization_profiles WHERE user_id = %s", (user_id,))
    row = cursor.fetchone()
    return row["organization_id"] if row else None


@org_manage_bp.route("/api/organization/packages/<int:package_id>", methods=["PUT"])
@jwt_required()
def update_package(package_id):
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can edit packages"}), 403
    user_id = int(get_jwt_identity())

    data = request.get_json() or {}
    category = data.get("service_category") or ""
    name = (data.get("package_name") or "").strip()
    description = (data.get("description") or "").strip()
    try:
        price = float(data.get("price"))
    except (TypeError, ValueError):
        return jsonify({"error": "Price must be a number"}), 400

    if category not in CATEGORIES:
        return jsonify({"error": "Choose catering, photography or decoration"}), 400
    if not name:
        return jsonify({"error": "Package name is required"}), 400
    if price <= 0:
        return jsonify({"error": "Price must be greater than zero"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            org_id = _org_id(cursor, user_id)
            if not org_id:
                return jsonify({"error": "Create your business profile first"}), 400
            cursor.execute(
                """UPDATE service_packages SET service_category = %s, package_name = %s,
                   description = %s, price = %s WHERE package_id = %s AND organization_id = %s""",
                (category, name, description, price, package_id, org_id)
            )
            if cursor.rowcount == 0:
                return jsonify({"error": "Package not found"}), 404
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Package updated"}), 200


@org_manage_bp.route("/api/organization/packages/<int:package_id>", methods=["DELETE"])
@jwt_required()
def delete_package(package_id):
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can delete packages"}), 403
    user_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            org_id = _org_id(cursor, user_id)
            if not org_id:
                return jsonify({"error": "Create your business profile first"}), 400

            placeholders = ",".join(["%s"] * len(OPEN_STATUSES))
            cursor.execute(
                f"""SELECT COUNT(*) AS total FROM booking_requests
                    WHERE package_id = %s AND organization_id = %s AND status IN ({placeholders})""",
                (package_id, org_id, *OPEN_STATUSES)
            )
            if cursor.fetchone()["total"] > 0:
                return jsonify({"error": "This package has open bookings. Finish or decline them before deleting it."}), 400

            cursor.execute(
                "DELETE FROM service_packages WHERE package_id = %s AND organization_id = %s",
                (package_id, org_id)
            )
            if cursor.rowcount == 0:
                return jsonify({"error": "Package not found"}), 404
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Package deleted"}), 200


def register_booking_guard(app):
    """Refuses a booking request when the provider has blocked the event's date.
    It runs before the booking route, so the existing route stays unchanged."""

    @app.before_request
    def check_provider_availability():
        if request.method != "POST" or request.path != "/api/bookings":
            return None

        data = request.get_json(silent=True) or {}
        event_id = data.get("event_id")
        package_id = data.get("package_id")
        if not event_id or not package_id:
            return None  # the booking route reports the missing fields

        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT e.event_date, p.organization_id
                       FROM events e, service_packages p
                       WHERE e.event_id = %s AND p.package_id = %s""",
                    (event_id, package_id)
                )
                row = cursor.fetchone()
                if not row:
                    return None

                cursor.execute(
                    """SELECT is_available FROM organization_availability
                       WHERE organization_id = %s AND available_date = %s""",
                    (row["organization_id"], row["event_date"])
                )
                blocked = cursor.fetchone()
        finally:
            conn.close()

        if blocked and blocked["is_available"] == 0:
            return jsonify({"error": "This provider isn't available on your event date"}), 409
        return None
