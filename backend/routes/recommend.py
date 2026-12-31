import os
import sys
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from db import get_connection

# The recommendation code lives in the project's ai folder
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)
from ai.recommendation import recommend_packages

rec_bp = Blueprint("recommend", __name__)

NOTE = ("These are suggestions based on matching words, location and budget. "
        "They are not a guarantee of quality. You choose which provider to book.")


@rec_bp.route("/api/services/recommend", methods=["GET"])
@jwt_required()
def recommend():
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can get suggestions"}), 403

    customer_id = int(get_jwt_identity())
    event_id = request.args.get("event_id")
    category = (request.args.get("category") or "").strip()
    if not event_id:
        return jsonify({"error": "Choose an event first"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT event_name, event_type, location, requirements, budget
                   FROM events WHERE event_id = %s AND customer_id = %s""",
                (event_id, customer_id)
            )
            event = cursor.fetchone()
            if not event:
                return jsonify({"error": "Event not found"}), 404

            sql = """
                SELECT p.package_id, p.service_category, p.package_name, p.description, p.price,
                       o.organization_id, o.business_name, o.location,
                       o.description AS business_description, o.services AS business_services
                FROM service_packages p
                JOIN organization_profiles o ON p.organization_id = o.organization_id
                JOIN users u ON o.user_id = u.user_id
                WHERE u.account_status = 'active' AND u.role = 'organization'
            """
            params = []
            if category:
                sql += " AND p.service_category = %s"
                params.append(category)
            cursor.execute(sql, params)
            packages = cursor.fetchall()
    finally:
        conn.close()

    event["budget"] = float(event["budget"] or 0)
    for p in packages:
        p["price"] = float(p["price"])

    results = recommend_packages(event, packages, top_n=6)
    return jsonify({
        "event_name": event["event_name"],
        "results": results,
        "note": NOTE,
    }), 200
