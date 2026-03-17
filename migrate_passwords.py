from werkzeug.security import generate_password_hash
from config import get_db_connection

conn = get_db_connection()
cur = conn.cursor(dictionary=True)

cur.execute("SELECT user_id, password FROM users WHERE password IS NOT NULL AND password <> ''")
rows = cur.fetchall()

for row in rows:
    uid = row["user_id"]
    pwd = row["password"]

    hashed = generate_password_hash(pwd)

    cur2 = conn.cursor()
    cur2.execute("UPDATE users SET password_hash=%s WHERE user_id=%s", (hashed, uid))
    conn.commit()
    cur2.close()

cur.close()
conn.close()

print("✔ Password migration complete!")
