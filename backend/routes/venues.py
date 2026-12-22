from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection

venue_bp = Blueprint("venues", __name__)

def require_venue_owner():
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can manage venues"}), 403
    return None

def owns_venue(cursor, venue_id, owner_id):
    cursor.execute(
        "SELECT venue_id FROM venues WHERE venue_id = %s AND owner_user_id = %s",
        (venue_id, owner_id)
    )
    return cursor.fetchone() is not None

@venue_bp.route("/api/venues", methods=["POST"])
@jwt_required()
def add_venue():
    denied = require_venue_owner()
    if denied:
        return denied

    owner_id = int(get_jwt_identity())
    data = request.get_json() or {}
    venue_name = (data.get("venue_name") or "").strip()
    if not venue_name:
        return jsonify({"error": "Venue name is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO venues (owner_user_id, venue_name, location, capacity,
                   facilities, description, rental_price)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (owner_id, venue_name, data.get("location", ""), data.get("capacity", 0),
                 data.get("facilities", ""), data.get("description", ""), data.get("rental_price", 0))
            )
            venue_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Venue added", "venue_id": venue_id}), 201

@venue_bp.route("/api/venues", methods=["GET"])
@jwt_required()
def list_my_venues():
    denied = require_venue_owner()
    if denied:
        return denied

    owner_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM venues WHERE owner_user_id = %s ORDER BY venue_name",
                (owner_id,)
            )
            venues = cursor.fetchall()
    finally:
        conn.close()

    for venue in venues:
        venue["rental_price"] = float(venue["rental_price"])
        venue["created_at"] = str(venue["created_at"])
    return jsonify(venues), 200

@venue_bp.route("/api/venues/<int:venue_id>", methods=["PUT"])
@jwt_required()
def update_venue(venue_id):
    denied = require_venue_owner()
    if denied:
        return denied

    owner_id = int(get_jwt_identity())
    data = request.get_json() or {}
    venue_name = (data.get("venue_name") or "").strip()
    if not venue_name:
        return jsonify({"error": "Venue name is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not owns_venue(cursor, venue_id, owner_id):
                return jsonify({"error": "Venue not found"}), 404
            cursor.execute(
                """UPDATE venues SET venue_name = %s, location = %s, capacity = %s,
                   facilities = %s, description = %s, rental_price = %s
                   WHERE venue_id = %s AND owner_user_id = %s""",
                (venue_name, data.get("location", ""), data.get("capacity", 0),
                 data.get("facilities", ""), data.get("description", ""),
                 data.get("rental_price", 0), venue_id, owner_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Venue updated"}), 200

@venue_bp.route("/api/venues/<int:venue_id>", methods=["DELETE"])
@jwt_required()
def delete_venue(venue_id):
    denied = require_venue_owner()
    if denied:
        return denied

    owner_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not owns_venue(cursor, venue_id, owner_id):
                return jsonify({"error": "Venue not found"}), 404
            cursor.execute(
                "DELETE FROM venues WHERE venue_id = %s AND owner_user_id = %s",
                (venue_id, owner_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Venue deleted"}), 200