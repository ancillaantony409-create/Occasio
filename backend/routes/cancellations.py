from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt, get_jwt_identity
from db import get_connection
from routes.notify import notify_user

cancel_bp = Blueprint("cancellations", __name__)

BOOKING_CANCELLABLE = ("pending", "clarification_requested", "accepted", "quoted", "confirmed")
RESERVATION_CANCELLABLE = ("pending", "date_suggested", "accepted")


def _reason_text(reason):
    return f" Reason: {reason}" if reason else ""


@cancel_bp.route("/api/bookings/<int:request_id>/cancel", methods=["PUT"])
@jwt_required()
def cancel_booking(request_id):
    role = get_jwt().get("role")
    user_id = int(get_jwt_identity())
    if role not in ("customer", "organization"):
        return jsonify({"error": "Only customers and organizations can cancel bookings"}), 403

    reason = ((request.get_json(silent=True) or {}).get("reason") or "").strip()[:255]

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            owner_check = "e.customer_id = %s" if role == "customer" else "o.user_id = %s"
            cursor.execute(
                f"""SELECT b.request_id, b.status, e.customer_id, e.event_name, o.user_id AS org_user_id
                    FROM booking_requests b
                    JOIN events e ON b.event_id = e.event_id
                    JOIN organization_profiles o ON b.organization_id = o.organization_id
                    WHERE b.request_id = %s AND {owner_check}""",
                (request_id, user_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Booking not found"}), 404
            if booking["status"] not in BOOKING_CANCELLABLE:
                return jsonify({"error": "This booking can no longer be cancelled"}), 400

            cursor.execute(
                "UPDATE booking_requests SET status = 'cancelled', cancel_reason = %s WHERE request_id = %s",
                (reason or None, request_id)
            )
        conn.commit()
    finally:
        conn.close()

    if role == "customer":
        notify_user(booking["org_user_id"],
                    f"The customer cancelled the booking for {booking['event_name']}.{_reason_text(reason)}")
    else:
        notify_user(booking["customer_id"],
                    f"The provider cancelled your booking for {booking['event_name']}.{_reason_text(reason)}")
    return jsonify({"message": "Booking cancelled"}), 200


@cancel_bp.route("/api/reservations/<int:reservation_id>/cancel", methods=["PUT"])
@jwt_required()
def cancel_reservation(reservation_id):
    role = get_jwt().get("role")
    user_id = int(get_jwt_identity())
    if role not in ("customer", "venue_owner"):
        return jsonify({"error": "Only customers and venue owners can cancel reservations"}), 403

    reason = ((request.get_json(silent=True) or {}).get("reason") or "").strip()[:255]

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            owner_check = "e.customer_id = %s" if role == "customer" else "v.owner_user_id = %s"
            cursor.execute(
                f"""SELECT r.reservation_id, r.status, r.venue_id, r.reservation_date,
                           e.customer_id, e.event_name, v.owner_user_id, v.venue_name
                    FROM venue_bookings r
                    JOIN events e ON r.event_id = e.event_id
                    JOIN venues v ON r.venue_id = v.venue_id
                    WHERE r.reservation_id = %s AND {owner_check}""",
                (reservation_id, user_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Reservation not found"}), 404
            if booking["status"] not in RESERVATION_CANCELLABLE:
                return jsonify({"error": "This reservation can no longer be cancelled"}), 400

            # An accepted date was blocked when it was agreed. Free it again.
            if booking["status"] == "accepted":
                cursor.execute(
                    """DELETE FROM venue_availability
                       WHERE venue_id = %s AND available_date = %s AND is_available = 0""",
                    (booking["venue_id"], booking["reservation_date"])
                )

            cursor.execute(
                "UPDATE venue_bookings SET status = 'cancelled', cancel_reason = %s WHERE reservation_id = %s",
                (reason or None, reservation_id)
            )
        conn.commit()
    finally:
        conn.close()

    if role == "customer":
        notify_user(booking["owner_user_id"],
                    f"The customer cancelled the venue booking for {booking['event_name']} at {booking['venue_name']}.{_reason_text(reason)}")
    else:
        notify_user(booking["customer_id"],
                    f"The venue cancelled your booking at {booking['venue_name']} for {booking['event_name']}.{_reason_text(reason)}")
    return jsonify({"message": "Reservation cancelled"}), 200
