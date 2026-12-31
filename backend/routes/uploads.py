import os
import uuid
from flask import Blueprint, jsonify, request, send_from_directory
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection

upload_bp = Blueprint("uploads", __name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXT = {"jpg", "jpeg", "png"}
MAX_BYTES = 2 * 1024 * 1024
MAX_PHOTOS = 6

os.makedirs(UPLOAD_DIR, exist_ok=True)


def looks_like_image(data, ext):
    # Check the file's real content, not just its name
    if ext in ("jpg", "jpeg"):
        return data[:3] == b"\xff\xd8\xff"
    if ext == "png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    return False


@upload_bp.route("/uploads/<path:filename>")
def serve_upload(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@upload_bp.route("/api/venues/<int:venue_id>/images", methods=["GET"])
def list_venue_images(venue_id):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT image_id, file_name FROM venue_images WHERE venue_id = %s ORDER BY image_id",
                (venue_id,)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["url"] = f"/uploads/{row['file_name']}"
    return jsonify(rows), 200


@upload_bp.route("/api/venues/<int:venue_id>/images", methods=["POST"])
@jwt_required()
def upload_venue_image(venue_id):
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can add photos"}), 403
    owner_id = int(get_jwt_identity())

    file = request.files.get("photo")
    if not file or file.filename == "":
        return jsonify({"error": "Please choose a photo"}), 400
    if "." not in file.filename:
        return jsonify({"error": "Only JPG or PNG photos are allowed"}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXT:
        return jsonify({"error": "Only JPG or PNG photos are allowed"}), 400

    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return jsonify({"error": "Each photo must be 2 MB or smaller"}), 400
    if not looks_like_image(data, ext):
        return jsonify({"error": "That file isn't a valid JPG or PNG photo"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT venue_id FROM venues WHERE venue_id = %s AND owner_user_id = %s",
                (venue_id, owner_id)
            )
            if not cursor.fetchone():
                return jsonify({"error": "Venue not found"}), 404

            cursor.execute("SELECT COUNT(*) AS total FROM venue_images WHERE venue_id = %s", (venue_id,))
            if cursor.fetchone()["total"] >= MAX_PHOTOS:
                return jsonify({"error": f"You can add up to {MAX_PHOTOS} photos per venue"}), 400

            file_name = f"venue{venue_id}_{uuid.uuid4().hex}.{ext}"
            with open(os.path.join(UPLOAD_DIR, file_name), "wb") as out:
                out.write(data)

            cursor.execute(
                "INSERT INTO venue_images (venue_id, file_name) VALUES (%s, %s)",
                (venue_id, file_name)
            )
            image_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Photo added", "image_id": image_id}), 201


@upload_bp.route("/api/venue-images/<int:image_id>", methods=["DELETE"])
@jwt_required()
def delete_venue_image(image_id):
    if get_jwt().get("role") != "venue_owner":
        return jsonify({"error": "Only venue owners can remove photos"}), 403
    owner_id = int(get_jwt_identity())

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT vi.image_id, vi.file_name FROM venue_images vi
                   JOIN venues v ON vi.venue_id = v.venue_id
                   WHERE vi.image_id = %s AND v.owner_user_id = %s""",
                (image_id, owner_id)
            )
            image = cursor.fetchone()
            if not image:
                return jsonify({"error": "Photo not found"}), 404

            cursor.execute("DELETE FROM venue_images WHERE image_id = %s", (image_id,))
        conn.commit()
    finally:
        conn.close()

    path = os.path.join(UPLOAD_DIR, image["file_name"])
    if os.path.exists(path):
        os.remove(path)
    return jsonify({"message": "Photo removed"}), 200
