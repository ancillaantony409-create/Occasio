from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt
from db import get_connection

activity_bp = Blueprint("activity", __name__)

TYPES = ["registration", "event", "booking", "quotation", "reservation", "complaint", "review", "decision"]

# A monitoring timeline. It shows who did what and when, but not private deal
# details: no quotation amounts, package or event names, or complaint subjects.
# Those stay with the customer and the provider.
FEED_SQL = """
SELECT 'registration' AS type, u.created_at AS happened_at,
       CONCAT(u.full_name, ' registered as ', u.role) AS description
FROM users u WHERE u.role <> 'admin'
UNION ALL
SELECT 'event', e.created_at, CONCAT(u.full_name, ' created an event')
FROM events e JOIN users u ON e.customer_id = u.user_id
UNION ALL
SELECT 'booking', b.created_at, CONCAT(u.full_name, ' requested a service from ', o.business_name)
FROM booking_requests b
JOIN events e ON b.event_id = e.event_id
JOIN users u ON e.customer_id = u.user_id
JOIN organization_profiles o ON b.organization_id = o.organization_id
UNION ALL
SELECT 'quotation', q.created_at, CONCAT(o.business_name, ' sent a quotation')
FROM quotations q
JOIN booking_requests b ON q.request_id = b.request_id
JOIN organization_profiles o ON b.organization_id = o.organization_id
UNION ALL
SELECT 'reservation', r.created_at,
       CONCAT(u.full_name, ' requested ', v.venue_name, ' on ', r.reservation_date)
FROM venue_bookings r
JOIN events e ON r.event_id = e.event_id
JOIN users u ON e.customer_id = u.user_id
JOIN venues v ON r.venue_id = v.venue_id
UNION ALL
SELECT 'complaint', c.created_at, CONCAT(u.full_name, ' sent a complaint')
FROM complaints c JOIN users u ON c.user_id = u.user_id
UNION ALL
SELECT 'review', rv.created_at, CONCAT(u.full_name, ' rated ', o.business_name, ' ', rv.rating, '/5')
FROM reviews rv
JOIN users u ON rv.customer_id = u.user_id
JOIN organization_profiles o ON rv.organization_id = o.organization_id
UNION ALL
SELECT 'decision', n.created_at, CONCAT('Admin decision sent to ', u.full_name, ': ', n.message)
FROM notifications n
JOIN users u ON n.user_id = u.user_id
WHERE n.message LIKE 'Your account%%'
"""


@activity_bp.route("/api/admin/activity", methods=["GET"])
@jwt_required()
def activity_feed():
    if get_jwt().get("role") != "admin":
        return jsonify({"error": "Admins only"}), 403

    kind = (request.args.get("type") or "").strip()
    try:
        limit = min(max(int(request.args.get("limit", 100)), 1), 300)
    except ValueError:
        limit = 100

    params = []
    sql = f"SELECT * FROM ({FEED_SQL}) AS feed"
    if kind:
        if kind not in TYPES:
            return jsonify({"error": "Invalid activity type"}), 400
        sql += " WHERE type = %s"
        params.append(kind)
    sql += " ORDER BY happened_at DESC LIMIT %s"
    params.append(limit)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            rows = cursor.fetchall()
    finally:
        conn.close()

    for row in rows:
        row["happened_at"] = str(row["happened_at"])
    return jsonify(rows), 200
