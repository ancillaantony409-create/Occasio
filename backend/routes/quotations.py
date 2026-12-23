from datetime import date
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection
from routes.notify import notify_user, customer_id_for_request, organization_user_id_for_request

quotation_bp = Blueprint("quotations", __name__)

@quotation_bp.route("/api/bookings/<int:request_id>/quotation", methods=["POST"])
@jwt_required()
def send_quotation(request_id):
    if get_jwt().get("role") != "organization":
        return jsonify({"error": "Only organizations can send quotations"}), 403

    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    total_amount = data.get("total_amount")
    if total_amount is None:
        return jsonify({"error": "Total amount is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            # The booking must belong to this organization and must be accepted
            cursor.execute(
                """SELECT b.request_id, b.status FROM booking_requests b
                   JOIN organization_profiles o ON b.organization_id = o.organization_id
                   WHERE b.request_id = %s AND o.user_id = %s""",
                (request_id, user_id)
            )
            booking = cursor.fetchone()
            if not booking:
                return jsonify({"error": "Booking not found"}), 404
            if booking["status"] != "accepted":
                return jsonify({"error": "Accept the booking request before sending a quotation"}), 400

            cursor.execute(
                """INSERT INTO quotations (request_id, total_amount, cost_breakdown,
                   terms_conditions, additional_notes, valid_until)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (request_id, total_amount,
                 data.get("cost_breakdown", ""), data.get("terms_conditions", ""),
                 data.get("additional_notes", ""), data.get("valid_until") or None)
            )
            quotation_id = cursor.lastrowid

            cursor.execute(
                "UPDATE booking_requests SET status = 'quoted' WHERE request_id = %s",
                (request_id,)
            )
        conn.commit()
    finally:
        conn.close()
    notify_user(customer_id_for_request(request_id), "A quotation has been received for your booking.")
    return jsonify({"message": "Quotation sent", "quotation_id": quotation_id}), 201

@quotation_bp.route("/api/bookings/<int:request_id>/quotation", methods=["GET"])
@jwt_required()
def get_quotation(request_id):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT q.* FROM quotations q
                   JOIN booking_requests b ON q.request_id = b.request_id
                   JOIN events e ON b.event_id = e.event_id
                   JOIN organization_profiles o ON b.organization_id = o.organization_id
                   WHERE q.request_id = %s AND (e.customer_id = %s OR o.user_id = %s)
                   ORDER BY q.created_at DESC LIMIT 1""",
                (request_id, int(get_jwt_identity()), int(get_jwt_identity()))
            )
            quotation = cursor.fetchone()
    finally:
        conn.close()

    if not quotation:
        return jsonify({"error": "No quotation found"}), 404
    quotation["total_amount"] = float(quotation["total_amount"])
    quotation["valid_until"] = str(quotation["valid_until"]) if quotation["valid_until"] else None
    quotation["created_at"] = str(quotation["created_at"])
    return jsonify(quotation), 200

@quotation_bp.route("/api/bookings/<int:request_id>/quotation/respond", methods=["PUT"])
@jwt_required()
def customer_respond_to_quotation(request_id):
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can respond to quotations"}), 403

    customer_id = int(get_jwt_identity())
    decision = (request.get_json() or {}).get("decision") or ""
    if decision not in ["accept", "reject"]:
        return jsonify({"error": "Decision must be accept or reject"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT b.request_id, b.status, q.quotation_id, q.valid_until, q.status AS quote_status
                   FROM booking_requests b
                   JOIN events e ON b.event_id = e.event_id
                   JOIN quotations q ON q.request_id = b.request_id
                   WHERE b.request_id = %s AND e.customer_id = %s
                   ORDER BY q.created_at DESC LIMIT 1""",
                (request_id, customer_id)
            )
            row = cursor.fetchone()
            if not row:
                return jsonify({"error": "Quotation not found"}), 404
            if row["status"] != "quoted" or row["quote_status"] != "sent":
                return jsonify({"error": "This quotation can no longer be answered"}), 400
            if decision == "accept" and row["valid_until"] and row["valid_until"] < date.today():
                return jsonify({"error": "This quotation has expired"}), 400

            if decision == "accept":
                cursor.execute("UPDATE quotations SET status = 'accepted' WHERE quotation_id = %s",
                               (row["quotation_id"],))
                cursor.execute("UPDATE booking_requests SET status = 'confirmed' WHERE request_id = %s",
                               (request_id,))
                message = "Quotation accepted. Booking confirmed."
            else:
                cursor.execute("UPDATE quotations SET status = 'rejected' WHERE quotation_id = %s",
                               (row["quotation_id"],))
                cursor.execute("UPDATE booking_requests SET status = 'accepted' WHERE request_id = %s",
                               (request_id,))
                message = "Quotation rejected. You can wait for a revised quote."
        conn.commit()
    finally:
        conn.close()
    notify_user(organization_user_id_for_request(request_id),
            f"The customer {'accepted' if decision == 'accept' else 'rejected'} your quotation.")
    return jsonify({"message": message}), 200