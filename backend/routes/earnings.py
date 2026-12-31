from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt
from db import get_connection

earn_bp = Blueprint("earnings", __name__)
DEFAULT_RATE = 5.0


def require_admin():
    if get_jwt().get("role") != "admin":
        return jsonify({"error": "Admins only"}), 403
    return None


def get_rate(cursor):
    cursor.execute("SELECT setting_value FROM platform_settings WHERE setting_key = 'commission_rate'")
    row = cursor.fetchone()
    return float(row["setting_value"]) if row else DEFAULT_RATE


@earn_bp.route("/api/admin/earnings", methods=["GET"])
@jwt_required()
def earnings_report():
    denied = require_admin()
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            rate = get_rate(cursor)

            # Service sales: quotations the customer accepted
            cursor.execute("SELECT COALESCE(SUM(total_amount), 0) AS sales, COUNT(*) AS deals FROM quotations WHERE status = 'accepted'")
            service = cursor.fetchone()

            # Venue sales: accepted reservations, valued at the venue's rent
            cursor.execute(
                """SELECT COALESCE(SUM(v.rental_price), 0) AS sales, COUNT(*) AS deals
                   FROM venue_bookings r JOIN venues v ON r.venue_id = v.venue_id
                   WHERE r.status = 'accepted'"""
            )
            venue = cursor.fetchone()

            cursor.execute(
                """SELECT DATE_FORMAT(created_at, '%Y-%m') AS month, SUM(total_amount) AS sales, COUNT(*) AS deals
                   FROM quotations WHERE status = 'accepted' GROUP BY month"""
            )
            service_months = cursor.fetchall()

            cursor.execute(
                """SELECT DATE_FORMAT(r.reservation_date, '%Y-%m') AS month, SUM(v.rental_price) AS sales, COUNT(*) AS deals
                   FROM venue_bookings r JOIN venues v ON r.venue_id = v.venue_id
                   WHERE r.status = 'accepted' GROUP BY month"""
            )
            venue_months = cursor.fetchall()
    finally:
        conn.close()

    service_sales = float(service["sales"])
    venue_sales = float(venue["sales"])
    total_sales = service_sales + venue_sales

    # Combine service and venue figures by month
    by_month = {}
    for row in service_months + venue_months:
        entry = by_month.setdefault(row["month"], {"month": row["month"], "sales": 0.0, "deals": 0})
        entry["sales"] += float(row["sales"] or 0)
        entry["deals"] += int(row["deals"] or 0)
    months = sorted(by_month.values(), key=lambda m: m["month"], reverse=True)[:6]
    for m in months:
        m["sales"] = round(m["sales"], 2)
        m["commission"] = round(m["sales"] * rate / 100, 2)

    return jsonify({
        "commission_rate": rate,
        "service_sales": round(service_sales, 2),
        "service_deals": int(service["deals"]),
        "venue_sales": round(venue_sales, 2),
        "venue_deals": int(venue["deals"]),
        "total_sales": round(total_sales, 2),
        "total_commission": round(total_sales * rate / 100, 2),
        "monthly": months,
    }), 200


@earn_bp.route("/api/admin/earnings/rate", methods=["PUT"])
@jwt_required()
def set_commission_rate():
    denied = require_admin()
    if denied:
        return denied

    try:
        rate = float((request.get_json() or {}).get("rate"))
    except (TypeError, ValueError):
        return jsonify({"error": "Rate must be a number"}), 400
    if rate < 0 or rate > 50:
        return jsonify({"error": "Rate must be between 0 and 50 percent"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO platform_settings (setting_key, setting_value) VALUES ('commission_rate', %s)
                   ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)""",
                (str(rate),)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": f"Commission set to {rate:g}%"}), 200
