from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt
from db import get_connection

admin_users_bp = Blueprint("admin_users", __name__)

VALID_ROLES = ["customer", "organization", "venue_owner"]
VALID_STATUS = ["pending", "active", "suspended", "rejected"]


@admin_users_bp.route("/api/admin/users", methods=["GET"])
@jwt_required()
def list_users():
    if get_jwt().get("role") != "admin":
        return jsonify({"error": "Admins only"}), 403

    role = (request.args.get("role") or "").strip()
    status = (request.args.get("status") or "").strip()
    search = (request.args.get("q") or "").strip()

    where = ["role <> 'admin'"]
    params = []

    if role == "providers":
        where.append("role IN ('organization', 'venue_owner')")
    elif role:
        if role not in VALID_ROLES:
            return jsonify({"error": "Invalid account type"}), 400
        where.append("role = %s")
        params.append(role)

    if status:
        if status not in VALID_STATUS:
            return jsonify({"error": "Invalid status"}), 400
        where.append("account_status = %s")
        params.append(status)

    if search:
        where.append("(full_name LIKE %s OR email LIKE %s)")
        params.extend([f"%{search}%", f"%{search}%"])

    sql = f"""SELECT user_id, full_name, email, phone, role, account_status, created_at
              FROM users WHERE {' AND '.join(where)} ORDER BY created_at DESC"""

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["created_at"] = str(row["created_at"])
    return jsonify(rows), 200
