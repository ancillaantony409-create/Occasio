from datetime import date
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from db import get_connection
from routes.notify import notify_user
from routes.reservations import is_date_free

venue_suggest_bp = Blueprint("venue_suggest", __name__)


@venue_suggest_bp.route("/api/reservations/suggested", methods=["GET"])
@jwt_required()
def my_suggestions():
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can view suggestions"}), 403
    customer_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.reservation_id, r.suggested_date, v.venue_name, e.event_name
                   FROM venue_bookings r
                   JOIN events e ON r.event_id = e.event_id
                   JOIN venues v ON r.venue_id = v.venue_id
                   WHERE e.customer_id = %s AND r.status = 'date_suggested'
                   ORDER BY r.created_at""",
                (customer_id,)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["suggested_date"] = str(row["suggested_date"])
    return jsonify(rows), 200


@venue_suggest_bp.route("/api/reservations/<int:reservation_id>/suggest", methods=["PUT"])
@jwt_required()
def suggest_date(reservation_id):
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can suggest dates"}), 403
    owner_id = int(get_jwt_identity())

    data = request.get_json() or {}
    try:
        chosen = date.fromisoformat(data.get("suggested_date") or "")
    except ValueError:
        return jsonify({"error": "Please choose a valid date"}), 400
    if chosen < date.today():
        return jsonify({"error": "The suggested date can't be in the past"}), 400
    note = (data.get("response") or "").strip()

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.reservation_id, r.venue_id, r.status, e.customer_id, e.event_name
                   FROM venue_bookings r
                   JOIN venues v ON r.venue_id = v.venue_id
                   JOIN events e ON r.event_id = e.event_id
                   WHERE r.reservation_id = %s AND v.owner_user_id = %s""",
                (reservation_id, owner_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Reservation not found"}), 404
            if booking["status"] != "pending":
                return jsonify({"error": "Only new requests can get a suggested date"}), 400
            if not is_date_free(cursor, booking["venue_id"], chosen):
                return jsonify({"error": "That date isn't free either"}), 409

            cursor.execute(
                """UPDATE venue_bookings SET status = 'date_suggested', suggested_date = %s,
                   owner_response = %s WHERE reservation_id = %s""",
                (chosen.isoformat(), note, reservation_id)
            )
        conn.commit()
    finally:
        conn.close()

    notify_user(booking["customer_id"],
                f"The venue suggested {chosen.isoformat()} for {booking['event_name']}. Please accept or decline.")
    return jsonify({"message": "Date suggested to the customer"}), 200


@venue_suggest_bp.route("/api/reservations/<int:reservation_id>/customer-response", methods=["PUT"])
@jwt_required()
def customer_respond(reservation_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can respond to suggested dates"}), 403
    customer_id = int(get_jwt_identity())

    decision = (request.get_json() or {}).get("decision") or ""
    if decision not in ("accept", "reject"):
        return jsonify({"error": "Decision must be accept or reject"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.reservation_id, r.venue_id, r.status, r.suggested_date,
                          v.owner_user_id, v.venue_name, e.event_name
                   FROM venue_bookings r
                   JOIN events e ON r.event_id = e.event_id
                   JOIN venues v ON r.venue_id = v.venue_id
                   WHERE r.reservation_id = %s AND e.customer_id = %s""",
                (reservation_id, customer_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Reservation not found"}), 404
            if booking["status"] != "date_suggested":
                return jsonify({"error": "There is no suggested date to answer"}), 400

            if decision == "reject":
                cursor.execute("UPDATE venue_bookings SET status = 'rejected' WHERE reservation_id = %s",
                               (reservation_id,))
                message = f"The customer declined the suggested date for {booking['event_name']}."
            else:
                if not is_date_free(cursor, booking["venue_id"], booking["suggested_date"]):
                    return jsonify({"error": "The suggested date has just been taken"}), 409
                cursor.execute(
                    """INSERT INTO venue_availability (venue_id, available_date, is_available)
                       VALUES (%s, %s, 0) ON DUPLICATE KEY UPDATE is_available = 0""",
                    (booking["venue_id"], booking["suggested_date"])
                )
                cursor.execute(
                    """UPDATE venue_bookings SET status = 'accepted', reservation_date = suggested_date
                       WHERE reservation_id = %s""",
                    (reservation_id,)
                )
                message = f"The customer accepted the suggested date for {booking['event_name']}."
        conn.commit()
    finally:
        conn.close()

    notify_user(booking["owner_user_id"], message)
    return jsonify({"message": "Accepted" if decision == "accept" else "Declined"}), 200
