from flask import Flask, render_template, request, redirect, session, jsonify
from flask_socketio import SocketIO
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from config import get_db_connection
import requests
import threading
import time

app = Flask(__name__)
app.secret_key = "supersecretkey123"

socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


# -------------------------------------------------------------------
# HOME PAGE
# -------------------------------------------------------------------
@app.route("/")
def home():
    return render_template("index.html")


@app.route("/home")
def homepage():
    return render_template("index.html")


# -------------------------------------------------------------------
# REGISTER (name + email + gender + contact + password)
# -------------------------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        gender = request.form["gender"]
        contact = request.form["contact"]
        password = request.form["password"]

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        if cursor.fetchone():
            return "Email already registered!"

        hashed_pw = generate_password_hash(password)

        cursor.execute("""
            INSERT INTO users (name, email, password_hash, gender, contact)
            VALUES (%s, %s, %s, %s, %s)
        """, (name, email, hashed_pw, gender, contact))

        conn.commit()
        cursor.close()
        conn.close()

        return redirect("/login")

    return render_template("register.html")


# -------------------------------------------------------------------
# LOGIN
# -------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":

        email = request.form["email"]
        password = request.form["password"]

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()

        if not user:
            return "User does not exist!"

        if not check_password_hash(user["password_hash"], password):
            return "Incorrect password!"

        # Save user session
        session["user_id"] = user["user_id"]
        session["name"] = user["name"]
        session["gender"] = user["gender"]
        session["contact"] = user["contact"]

        cursor.close()
        conn.close()

        return redirect("/dashboard")

    return render_template("login.html")


# -------------------------------------------------------------------
# LOGOUT
# -------------------------------------------------------------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# -------------------------------------------------------------------
# DASHBOARD
# -------------------------------------------------------------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    return render_template(
        "dashboard.html",
        name=session["name"],
        gender=session["gender"],
        contact=session["contact"]
    )


# -------------------------------------------------------------------
# PROFILE PAGE
# -------------------------------------------------------------------
@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT name, email, gender, contact 
        FROM users WHERE user_id=%s
    """, (session["user_id"],))

    user = cursor.fetchone()

    cursor.close()
    conn.close()

    return render_template("profile.html", user=user)


# -------------------------------------------------------------------
# ADD TRANSACTION
# -------------------------------------------------------------------
@app.route("/add_transaction", methods=["GET", "POST"])
def add_transaction():
    if "user_id" not in session:
        return redirect("/login")

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT asset_id, symbol, name FROM assets")
    assets = cursor.fetchall()

    if request.method == "POST":
        user_id = session["user_id"]
        asset_id = request.form["asset_id"]
        txn_type = request.form["txn_type"]
        quantity = float(request.form["quantity"])
        price = float(request.form["price"])

        cursor.execute("""
            INSERT INTO transactions (user_id, asset_id, txn_type, quantity, price, txn_date)
            VALUES (%s, %s, %s, %s, %s, NOW())
        """, (user_id, asset_id, txn_type, quantity, price))

        conn.commit()
        cursor.close()
        conn.close()

        return redirect("/dashboard")

    cursor.close()
    conn.close()
    return render_template("add_transaction.html", assets=assets)


# -------------------------------------------------------------------
# PORTFOLIO SUMMARY API
# -------------------------------------------------------------------
@app.route("/api/portfolio_summary")
def api_summary():
    if "user_id" not in session:
        return {"error": "Login required"}

    user_id = session["user_id"]

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    query = """
        SELECT a.asset_id, a.symbol, a.name,
               SUM(t.quantity) AS total_qty,
               SUM(t.quantity * t.price) AS invested,
               a.current_price
        FROM transactions t
        JOIN assets a ON t.asset_id = a.asset_id
        WHERE t.user_id = %s
        GROUP BY a.asset_id
    """

    cursor.execute(query, (user_id,))
    rows = cursor.fetchall()

    assets = []
    total_invested = 0
    total_current = 0

    for r in rows:
        qty = float(r["total_qty"])
        invested = float(r["invested"])
        price = float(r["current_price"])

        current_value = qty * price
        pl = current_value - invested

        total_invested += invested
        total_current += current_value

        assets.append({
            "asset_id": r["asset_id"],
            "symbol": r["symbol"],
            "name": r["name"],
            "total_qty": qty,
            "invested": invested,
            "current_price": price,
            "current_value": current_value,
            "profit_loss": pl
        })

    cursor.close()
    conn.close()

    return jsonify({
        "total_invested": total_invested,
        "total_current": total_current,
        "total_pl": total_current - total_invested,
        "assets": assets
    })


# -------------------------------------------------------------------
# PRICE HISTORY API
# -------------------------------------------------------------------
@app.route("/api/price_history/<int:asset_id>")
def api_price_history(asset_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT price, timestamp 
        FROM market_prices
        WHERE asset_id=%s ORDER BY timestamp ASC
    """, (asset_id,))

    rows = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(rows)


# -------------------------------------------------------------------
# BACKGROUND PRICE UPDATER
# -------------------------------------------------------------------
def fetch_prices_thread():
    while True:
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute("SELECT asset_id, symbol FROM assets")
            assets = cursor.fetchall()

            symbols = ",".join(a["symbol"] for a in assets)

            url = f"https://api.coingecko.com/api/v3/simple/price?ids={symbols}&vs_currencies=usd"
            r = requests.get(url).json()

            for a in assets:
                sym = a["symbol"]
                asset_id = a["asset_id"]

                if sym not in r:
                    continue

                price = float(r[sym]["usd"])

                cursor.execute(
                    "UPDATE assets SET current_price=%s WHERE asset_id=%s",
                    (price, asset_id)
                )

                cursor.execute("""
                    INSERT INTO market_prices (asset_id, price, timestamp)
                    VALUES (%s, %s, %s)
                """, (asset_id, price, datetime.now()))

                conn.commit()

                socketio.emit("price_update", {
                    "symbol": sym,
                    "asset_id": asset_id,
                    "price": price
                })

            cursor.close()
            conn.close()

        except Exception as e:
            print("Price updater error:", e)

        time.sleep(10)


threading.Thread(target=fetch_prices_thread, daemon=True).start()

# -------------------------------------------------------------------
# RUN APP
# -------------------------------------------------------------------
if __name__ == "__main__":
    socketio.run(app, debug=True, port=5000)
