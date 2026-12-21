import bcrypt
from db import get_connection

def create_admin(full_name, email, password):
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT user_id FROM users WHERE email = %s", (email.lower(),))
            if cursor.fetchone():
                print("An account with this email already exists.")
                return
            cursor.execute(
                """INSERT INTO users (full_name, email, password_hash, role, account_status)
                   VALUES (%s, %s, %s, 'admin', 'active')""",
                (full_name, email.lower(), password_hash)
            )
        conn.commit()
        print("Admin account created:", email)
    finally:
        conn.close()

if __name__ == "__main__":
    create_admin("Occasio Admin", "admin@occasio.com", "admin123")