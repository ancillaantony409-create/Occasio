import os
import re
import uuid
import bcrypt
from flask import Blueprint, jsonify, request, send_from_directory
from flask_jwt_extended import jwt_required, get_jwt
from db import get_connection
from routes.notify import notify_user

doc_bp = Blueprint("documents", __name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE_DIR = os.path.join(BASE_DIR, "private_docs")   # not served to the public
ALLOWED_EXT = {"jpg", "jpeg", "png", "pdf"}
MAX_BYTES = 2 * 1024 * 1024
PROVIDER_ROLES = ["organization", "venue_owner"]

os.makedirs(PRIVATE_DIR, exist_ok=True)


def valid_document(data, ext):
    # Check the real file content, not just the file name
    if ext in ("jpg", "jpeg"):
        return data[:3] == b"\xff\xd8\xff"
    if ext == "png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if ext == "pdf":
        return data[:5] == b"%PDF-"
    return False


def read_document(file_obj, label):
    if not file_obj or file_obj.filename == "":
        raise ValueError(f"Please upload the {label}.")
    if "." not in file_obj.filename:
        raise ValueError(f"{label}: only JPG, PNG or PDF files are allowed.")
    ext = file_obj.filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_EXT:
        raise ValueError(f"{label}: only JPG, PNG or PDF files are allowed.")
    data = file_obj.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{label}: the file must be 2 MB or smaller.")
    if not valid_document(data, ext):
        raise ValueError(f"{label}: that file isn't a valid JPG, PNG or PDF.")
    return ext, data


def save_document(cursor, user_id, doc_type, ext, data):
    file_name = f"user{user_id}_{uuid.uuid4().hex}.{ext}"
    with open(os.path.join(PRIVATE_DIR, file_name), "wb") as out:
        out.write(data)
    cursor.execute(
        "INSERT INTO provider_documents (user_id, document_type, file_name) VALUES (%s, %s, %s)",
        (user_id, doc_type, file_name)
    )


# ---------- Registration for event organizations and venue owners ----------
@doc_bp.route("/api/auth/register-provider", methods=["POST"])
def register_provider():
    full_name = (request.form.get("full_name") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    phone = (request.form.get("phone") or "").strip()
    role = request.form.get("role") or ""

    if role not in PROVIDER_ROLES:
        return jsonify({"error": "Invalid account type"}), 400
    if not full_name or not email or not password:
        return jsonify({"error": "Name, email and password are required"}), 400
    if not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"error": "Invalid email address"}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400

    try:
        id_ext, id_data = read_document(request.files.get("id_proof"), "ID proof")
        biz_ext, biz_data = read_document(request.files.get("business_doc"), "Business document")
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email,))
            if cursor.fetchone():
                return jsonify({"error": "This email is already registered"}), 409

            cursor.execute(
                """INSERT INTO users (full_name, email, password_hash, phone, role, account_status)
                   VALUES (%s, %s, %s, %s, %s, 'pending')""",
                (full_name, email, password_hash, phone, role)
            )
            user_id = cursor.lastrowid
            save_document(cursor, user_id, "id_proof", id_ext, id_data)
            save_document(cursor, user_id, "business_doc", biz_ext, biz_data)
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Registration received. An admin will check your documents before approving your account."}), 201


# ---------- Admin: list, view and review ----------
def require_admin():
    if get_jwt().get("role") != "admin":
        return jsonify({"error": "Admins only"}), 403
    return None


@doc_bp.route("/api/admin/users/<int:user_id>/documents", methods=["GET"])
@jwt_required()
def list_user_documents(user_id):
    denied = require_admin()
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT document_id, document_type, file_name, uploaded_at
                   FROM provider_documents WHERE user_id = %s ORDER BY document_id""",
                (user_id,)
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["uploaded_at"] = str(row["uploaded_at"])
        del row["file_name"]
    return jsonify(rows), 200


@doc_bp.route("/api/admin/documents/<int:document_id>/file", methods=["GET"])
@jwt_required()
def view_document(document_id):
    denied = require_admin()
    if denied:
        return denied

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT file_name FROM provider_documents WHERE document_id = %s", (document_id,))
            row = cursor.fetchone()
    finally:
        conn.close()

    if not row:
        return jsonify({"error": "Document not found"}), 404
    return send_from_directory(PRIVATE_DIR, row["file_name"])


@doc_bp.route("/api/admin/users/<int:user_id>/review", methods=["PUT"])
@jwt_required()
def review_provider(user_id):
    denied = require_admin()
    if denied:
        return denied

    data = request.get_json() or {}
    decision = data.get("decision") or ""
    reason = (data.get("reason") or "").strip()

    if decision not in ("approve", "decline"):
        return jsonify({"error": "Decision must be approve or decline"}), 400
    if decision == "decline" and not reason:
        return jsonify({"error": "Please give a reason for declining"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE user_id = %s AND role IN ('organization', 'venue_owner')", (user_id,))
            if not cursor.fetchone():
                return jsonify({"error": "Account not found"}), 404

            new_status = "active" if decision == "approve" else "rejected"
            cursor.execute("UPDATE users SET account_status = %s WHERE user_id = %s", (new_status, user_id))
        conn.commit()
    finally:
        conn.close()

    if decision == "approve":
        notify_user(user_id, "Your account has been approved. You can now sign in.")
        return jsonify({"message": "Account approved"}), 200

    notify_user(user_id, f"Your account request was declined. Reason: {reason}")
    return jsonify({"message": "Account declined"}), 200
