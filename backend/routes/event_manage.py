from datetime import date
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection

event_manage_bp = Blueprint("event_manage", __name__)

EVENT_TYPES = ["wedding", "engagement", "birthday", "bridal_shower",
               "baptism", "anniversary", "baby_shower", "housewarming"]

@event_manage_bp.route("/api/events/<int:event_id>", methods=["GET"])
@jwt_required()
def get_event(event_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can view their events"}), 403

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM events WHERE event_id = %s AND customer_id = %s",
                (event_id, customer_id)
            )
            event = cursor.fetchone()
    finally:
        conn.close()

    if not event:
        return jsonify({"error": "Event not found"}), 404

    event["event_date"] = str(event["event_date"])
    event["created_at"] = str(event["created_at"])
    event["budget"] = float(event["budget"])
    return jsonify(event), 200

@event_manage_bp.route("/api/events/<int:event_id>", methods=["PUT"])
@jwt_required()
def update_event(event_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can edit events"}), 403

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM events WHERE event_id = %s AND customer_id = %s",
                (event_id, customer_id)
            )
            event = cursor.fetchone()
            if not event:
                return jsonify({"error": "Event not found"}), 404
            if event["status"] in ["cancelled", "completed"]:
                return jsonify({"error": "This event can no longer be edited"}), 400

            # Keep the current value for any field not sent in the request
            event_type = data.get("event_type", event["event_type"])
            event_name = (data.get("event_name", event["event_name"]) or "").strip()
            event_date = data.get("event_date", str(event["event_date"]))
            location = (data.get("location", event["location"] or "") or "").strip()
            guest_count = data.get("guest_count", event["guest_count"])
            budget = data.get("budget", event["budget"])
            requirements = (data.get("requirements", event["requirements"] or "") or "").strip()

            if event_type not in EVENT_TYPES:
                return jsonify({"error": "Invalid event type"}), 400
            if not event_name or not event_date:
                return jsonify({"error": "Event name and date are required"}), 400

            cursor.execute(
                """UPDATE events SET event_type = %s, event_name = %s, event_date = %s,
                   location = %s, guest_count = %s, budget = %s, requirements = %s
                   WHERE event_id = %s AND customer_id = %s""",
                (event_type, event_name, event_date, location, guest_count,
                 budget, requirements, event_id, customer_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Event updated"}), 200

@event_manage_bp.route("/api/events/<int:event_id>/cancel", methods=["PUT"])
@jwt_required()
def cancel_event(event_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can cancel events"}), 403

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM events WHERE event_id = %s AND customer_id = %s",
                (event_id, customer_id)
            )
            event = cursor.fetchone()
            if not event:
                return jsonify({"error": "Event not found"}), 404
            if event["status"] == "cancelled":
                return jsonify({"error": "This event is already cancelled"}), 400
            if event["status"] == "completed":
                return jsonify({"error": "Completed events cannot be cancelled"}), 400

            cursor.execute(
                "UPDATE events SET status = 'cancelled' WHERE event_id = %s AND customer_id = %s",
                (event_id, customer_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Event cancelled"}), 200