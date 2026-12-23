from db import get_connection

def notify_user(user_id, message):
    """Saves a notification for a user. Does nothing if user_id is missing."""
    if not user_id:
        return
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO notifications (user_id, message) VALUES (%s, %s)",
                (user_id, message)
            )
        conn.commit()
    finally:
        conn.close()

def _find_one(sql, param):
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, (param,))
            return cursor.fetchone()
    finally:
        conn.close()

def customer_id_for_request(request_id):
    row = _find_one(
        """SELECT e.customer_id FROM booking_requests b
           JOIN events e ON b.event_id = e.event_id
           WHERE b.request_id = %s""",
        request_id
    )
    return row["customer_id"] if row else None

def customer_id_for_reservation(reservation_id):
    row = _find_one(
        """SELECT e.customer_id FROM venue_bookings r
           JOIN events e ON r.event_id = e.event_id
           WHERE r.reservation_id = %s""",
        reservation_id
    )
    return row["customer_id"] if row else None

def organization_user_id_for_request(request_id):
    row = _find_one(
        """SELECT o.user_id FROM booking_requests b
           JOIN organization_profiles o ON b.organization_id = o.organization_id
           WHERE b.request_id = %s""",
        request_id
    )
    return row["user_id"] if row else None