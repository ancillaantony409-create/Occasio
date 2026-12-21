import os
import pymysql
from dotenv import load_dotenv

load_dotenv()

def get_connection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "occasio_db"),
        cursorclass=pymysql.cursors.DictCursor
    )

if __name__ == "__main__":
    conn = get_connection()
    with conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE() AS db")
        print("Connected to:", cursor.fetchone()["db"])
    conn.close()