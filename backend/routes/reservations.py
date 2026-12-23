from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection
from routes.venues import owns_venue
from routes.notify import notify_user, customer_id_for_reservation

reservation_bp = Blueprint("reservations", __name__)

def is_date_free(cursor, venue_id, date):
    # Blocked by the owner?
    cursor.execute(
        "SELECT is_available FROM venue_availability WHERE venue_id = %s AND available_date = %s",
        (venue_id, date)
    )
    row = cursor.fetchone()
    if row and row["is_available"] == 0:
        return False
    # Already taken by an accepted reservation?
    cursor.execute(
        "SELECT reservation_id FROM venue_bookings WHERE venue_id = %s AND reservation_date = %s AND status = 'accepted'",
        (venue_id, date)
    )
    return cursor.fetchone() is None

@reservation_bp.route("/api/venues/<int:venue_id>/availability", methods=["GET"])
@jwt_required()
def get_availability(venue_id):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT available_date, is_available FROM venue_availability WHERE venue_id = %s ORDER BY available_date",
                (venue_id,)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["available_date"] = str(row["available_date"])
    return jsonify(rows), 200

@reservation_bp.route("/api/venues/<int:venue_id>/availability", methods=["PUT"])
@jwt_required()
def set_availability(venue_id):
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can set availability"}), 403

    owner_id = int(get_jwt_identity())
    data = request.get_json() or {}
    date = data.get("date") or ""
    is_available = 1 if data.get("is_available", True) else 0
    if not date:
        return jsonify({"error": "Date is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not owns_venue(cursor, venue_id, owner_id):
                return jsonify({"error": "Venue not found"}), 404
            cursor.execute(
                """INSERT INTO venue_availability (venue_id, available_date, is_available)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE is_available = VALUES(is_available)""",
                (venue_id, date, is_available)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Availability saved"}), 200

@reservation_bp.route("/api/venues/search", methods=["GET"])
@jwt_required()
def search_venues():
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can search venues"}), 403

    location = request.args.get("location", "").strip()
    min_capacity = request.args.get("min_capacity", "").strip()
    max_price = request.args.get("max_price", "").strip()

    query = """
        SELECT v.venue_id, v.venue_name, v.location, v.capacity, v.facilities,
               v.description, v.rental_price
        FROM venues v
        JOIN users u ON v.owner_user_id = u.user_id
        WHERE u.account_status = 'active' AND u.role = 'venue_owner'
    """
    params = []
    if location:
        query += " AND v.location LIKE %s"
        params.append(f"%{location}%")
    if min_capacity:
        query += " AND v.capacity >= %s"
        params.append(min_capacity)
    if max_price:
        query += " AND v.rental_price <= %s"
        params.append(max_price)
    query += " ORDER BY v.rental_price"

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(query, params)
            venues = cursor.fetchall()
    finally:
        conn.close()

    for venue in venues:
        venue["rental_price"] = float(venue["rental_price"])
    return jsonify(venues), 200

@reservation_bp.route("/api/reservations", methods=["POST"])
@jwt_required()
def create_reservation():
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can request reservations"}), 403

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}
    event_id = data.get("event_id")
    venue_id = data.get("venue_id")
    reservation_date = data.get("reservation_date") or ""
    if not event_id or not venue_id or not reservation_date:
        return jsonify({"error": "Event, venue and date are required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT event_id FROM events WHERE event_id = %s AND customer_id = %s",
                (event_id, customer_id)
            )
            if not cursor.fetchone():
                return jsonify({"error": "Event not found"}), 404

            cursor.execute("SELECT venue_id FROM venues WHERE venue_id = %s", (venue_id,))
            if not cursor.fetchone():
                return jsonify({"error": "Venue not found"}), 404

            if not is_date_free(cursor, venue_id, reservation_date):
                return jsonify({"error": "Venue is not available on that date"}), 409

            cursor.execute(
                """INSERT INTO venue_bookings (event_id, venue_id, reservation_date)
                   VALUES (%s, %s, %s)""",
                (event_id, venue_id, reservation_date)
            )
            reservation_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Reservation request sent", "reservation_id": reservation_id}), 201

@reservation_bp.route("/api/reservations", methods=["GET"])
@jwt_required()
def list_reservations():
    user_id = int(get_jwt_identity())
    role = get_jwt().get("role")

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if role == "customer":
                cursor.execute(
                    """SELECT r.reservation_id, r.reservation_date, r.status, r.suggested_date,
                              r.owner_response, r.created_at, e.event_name, v.venue_name
                       FROM venue_bookings r
                       JOIN events e ON r.event_id = e.event_id
                       JOIN venues v ON r.venue_id = v.venue_id
                       WHERE e.customer_id = %s ORDER BY r.created_at""",
                    (user_id,)
                )
            elif role == "venue_owner":
                cursor.execute(
                    """SELECT r.reservation_id, r.reservation_date, r.status, r.suggested_date,
                              r.owner_response, r.created_at, e.event_name, e.guest_count, v.venue_name
                       FROM venue_bookings r
                       JOIN events e ON r.event_id = e.event_id
                       JOIN venues v ON r.venue_id = v.venue_id
                       WHERE v.owner_user_id = %s ORDER BY r.created_at""",
                    (user_id,)
                )
            else:
                return jsonify({"error": "Not allowed"}), 403
            reservations = cursor.fetchall()
    finally:
        conn.close()

    for r in reservations:
        r["reservation_date"] = str(r["reservation_date"])
        r["suggested_date"] = str(r["suggested_date"]) if r["suggested_date"] else None
        r["created_at"] = str(r["created_at"])
    return jsonify(reservations), 200

@reservation_bp.route("/api/reservations/<int:reservation_id>/respond", methods=["PUT"])
@jwt_required()
def respond_to_reservation(reservation_id):
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can respond to reservations"}), 403

    owner_id = int(get_jwt_identity())
    data = request.get_json() or {}
    status = data.get("status") or ""
    response_text = (data.get("response") or "").strip()
    suggested_date = data.get("suggested_date") or None

    if status not in ["accepted", "rejected", "date_suggested"]:
        return jsonify({"error": "Status must be accepted, rejected or date_suggested"}), 400
    if status == "date_suggested" and not suggested_date:
        return jsonify({"error": "A suggested date is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT r.reservation_id, r.venue_id, r.reservation_date
                   FROM venue_bookings r
                   JOIN venues v ON r.venue_id = v.venue_id
                   WHERE r.reservation_id = %s AND v.owner_user_id = %s""",
                (reservation_id, owner_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Reservation not found"}), 404

            if status == "accepted":
                if not is_date_free(cursor, booking["venue_id"], booking["reservation_date"]):
                    return jsonify({"error": "This date is already taken"}), 409
                # Block the date so no one else can book it
                cursor.execute(
                    """INSERT INTO venue_availability (venue_id, available_date, is_available)
                       VALUES (%s, %s, 0)
                       ON DUPLICATE KEY UPDATE is_available = 0""",
                    (booking["venue_id"], booking["reservation_date"])
                )

            cursor.execute(
                """UPDATE venue_bookings SET status = %s, suggested_date = %s, owner_response = %s
                   WHERE reservation_id = %s""",
                (status, suggested_date if status == "date_suggested" else None,
                 response_text, reservation_id)
            )
        conn.commit()
    finally:
        conn.close()
    notify_user(customer_id_for_reservation(reservation_id), f"Your venue reservation was {status}.")
    return jsonify({"message": f"Reservation {status}"}), 200
    @reservation_bp.route("/api/reservations/<int:reservation_id>/customer-response", methods=["PUT"])
@jwt_required()
def customer_respond_to_suggestion(reservation_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can respond to suggested dates"}), 403

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}
    decision = data.get("decision") or ""
    if decision not in ["accept", "reject"]:
        return jsonify({"error": "Decision must be accept or reject"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # The reservation must belong to one of this customer's events
            cursor.execute(
                """SELECT r.reservation_id, r.venue_id, r.status, r.suggested_date
                   FROM venue_bookings r
                   JOIN events e ON r.event_id = e.event_id
                   WHERE r.reservation_id = %s AND e.customer_id = %s""",
                (reservation_id, customer_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Reservation not found"}), 404
            if booking["status"] != "date_suggested":
                return jsonify({"error": "This reservation has no suggested date to respond to"}), 400

            if decision == "reject":
                cursor.execute(
                    "UPDATE venue_bookings SET status = 'rejected' WHERE reservation_id = %s",
                    (reservation_id,)
                )
                conn.commit()
                return jsonify({"message": "Suggested date rejected"}), 200

            # Accept: the suggested date must still be free
            suggested = booking["suggested_date"]
            if not is_date_free(cursor, booking["venue_id"], suggested):
                return jsonify({"error": "The suggested date is no longer available"}), 409

            # Block the date and confirm the reservation on that date
            cursor.execute(
                """INSERT INTO venue_availability (venue_id, available_date, is_available)
                   VALUES (%s, %s, 0)
                   ON DUPLICATE KEY UPDATE is_available = 0""",
                (booking["venue_id"], suggested)
            )
            cursor.execute(
                """UPDATE venue_bookings
                   SET status = 'accepted', reservation_date = %s
                   WHERE reservation_id = %s""",
                (suggested, reservation_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Suggested date accepted"}), 200