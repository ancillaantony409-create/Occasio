import os
import uuid
import bcrypt
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from db import get_connection

profile_bp = Blueprint("profile", __name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")   # served at /uploads/<filename>
ALLOWED_EXT = {"jpg", "jpeg", "png"}
MAX_BYTES = 2 * 1024 * 1024
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _valid_image(data, ext):
    if ext in ("jpg", "jpeg"):
        return data[:3] == b"\xff\xd8\xff"
    if ext == "png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    return False


def _remove_file(filename):
    if filename:
        path = os.path.join(UPLOAD_DIR, os.path.basename(filename))
        if os.path.isfile(path):
            os.remove(path)


@profile_bp.route("/api/profile/me", methods=["GET"])
@jwt_required()
def get_profile():
    user_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT full_name, email, phone, role, location, profile_photo FROM users WHERE user_id = %s",
                (user_id,)
            )
            row = cursor.fetchone()
    finally:
        conn.close()
    if not row:
        return jsonify({"error": "Account not found"}), 404
    return jsonify(row), 200


@profile_bp.route("/api/profile/me", methods=["PUT"])
@jwt_required()
def update_profile():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    full_name = (data.get("full_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    location = (data.get("location") or "").strip()

    if not full_name:
        return jsonify({"error": "Full name is required"}), 400
    if len(location) > 150:
        return jsonify({"error": "Location must be 150 characters or fewer"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET full_name = %s, phone = %s, location = %s WHERE user_id = %s",
                (full_name, phone, location or None, user_id)
            )
            cursor.execute("SELECT profile_photo FROM users WHERE user_id = %s", (user_id,))
            photo = cursor.fetchone()["profile_photo"]
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Profile updated", "full_name": full_name, "phone": phone,
                    "location": location, "profile_photo": photo}), 200


@profile_bp.route("/api/profile/photo", methods=["POST"])
@jwt_required()
def upload_photo():
    user_id = int(get_jwt_identity())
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
        return jsonify({"error": "The photo must be 2 MB or smaller"}), 400
    if not _valid_image(data, ext):
        return jsonify({"error": "That file isn't a valid JPG or PNG photo"}), 400

    new_name = f"profile_{user_id}_{uuid.uuid4().hex}.{ext}"
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT profile_photo FROM users WHERE user_id = %s", (user_id,))
            old = cursor.fetchone()["profile_photo"]
            cursor.execute("UPDATE users SET profile_photo = %s WHERE user_id = %s", (new_name, user_id))
        conn.commit()
    finally:
        conn.close()

    with open(os.path.join(UPLOAD_DIR, new_name), "wb") as out:
        out.write(data)
    _remove_file(old)

    return jsonify({"message": "Photo updated", "profile_photo": new_name}), 200


@profile_bp.route("/api/profile/photo", methods=["DELETE"])
@jwt_required()
def remove_photo():
    user_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT profile_photo FROM users WHERE user_id = %s", (user_id,))
            old = cursor.fetchone()["profile_photo"]
            cursor.execute("UPDATE users SET profile_photo = NULL WHERE user_id = %s", (user_id,))
        conn.commit()
    finally:
        conn.close()

    _remove_file(old)
    return jsonify({"message": "Photo removed", "profile_photo": None}), 200


@profile_bp.route("/api/profile/password", methods=["PUT"])
@jwt_required()
def change_password():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""

    if len(new) < 6:
        return jsonify({"error": "New password must be at least 6 characters"}), 400
    if new == current:
        return jsonify({"error": "Choose a password different from your current one"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT password_hash FROM users WHERE user_id = %s", (user_id,))
            row = cursor.fetchone()
            if not row or not bcrypt.checkpw(current.encode("utf-8"), row["password_hash"].encode("utf-8")):
                return jsonify({"error": "Your current password is incorrect"}), 400
            new_hash = bcrypt.hashpw(new.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            cursor.execute("UPDATE users SET password_hash = %s WHERE user_id = %s", (new_hash, user_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"message": "Password changed"}), 200
