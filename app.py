import os
import sqlite3
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory

try:
    from flask_cors import CORS
    cors_available = True
except ImportError:
    cors_available = False

app = Flask(__name__)
if cors_available:
    CORS(app)

DB_FILE = "cafe_orders.db"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def init_db():
    """Creates the database and table if they don't exist. Migrates if needed."""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_group_id INTEGER,
            item TEXT NOT NULL,
            size TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            addon TEXT NOT NULL,
            total_amount REAL NOT NULL,
            timestamp TEXT NOT NULL,
            payment_method TEXT DEFAULT 'Cash'
        )
    """)
    # Migrate: add order_group_id column if missing (older DB)
    cursor.execute("PRAGMA table_info(orders)")
    cols = [row[1] for row in cursor.fetchall()]
    if "order_group_id" not in cols:
        cursor.execute("ALTER TABLE orders ADD COLUMN order_group_id INTEGER")
        # Backfill: assign sequential group IDs to existing rows
        cursor.execute("SELECT DISTINCT timestamp FROM orders ORDER BY id")
        timestamps = [r[0] for r in cursor.fetchall()]
        for i, ts in enumerate(timestamps, start=1001):
            cursor.execute(
                "UPDATE orders SET order_group_id = ? WHERE timestamp = ? AND order_group_id IS NULL",
                (i, ts)
            )
    if "payment_method" not in cols:
        cursor.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'Cash'")
    conn.commit()
    conn.close()


# ── Serve HTML pages via Flask ────────────────────────────────────────────────
@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "cake.html")

@app.route("/orders")
def orders_page():
    return send_from_directory(BASE_DIR, "orders.html")


# ── API: Save a new order ─────────────────────────────────────────────────────
@app.route("/api/order", methods=["POST"])
def save_order():
    try:
        data = request.json
        orders = data.get("orders", [])
        payment_method = data.get("payment_method", "Cash")

        if not orders:
            return jsonify({"status": "error", "message": "No items in order"}), 400

        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()

        # Next group ID
        cursor.execute("SELECT MAX(order_group_id) FROM orders")
        max_id = cursor.fetchone()[0]
        next_order_id = 1001 if max_id is None else max_id + 1

        for item in orders:
            cursor.execute(
                """
                INSERT INTO orders (order_group_id, item, size, quantity, addon, total_amount, timestamp, payment_method)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    next_order_id,
                    item["item"],
                    item["size"],
                    item["quantity"],
                    item["addon"],
                    item["total"],
                    current_time,
                    payment_method,
                ),
            )

        conn.commit()
        conn.close()

        return jsonify({
            "status": "success",
            "message": "Order saved successfully!",
            "order_id": next_order_id,
            "time": current_time,
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ── API: Get all orders (grouped) ─────────────────────────────────────────────
@app.route("/api/orders", methods=["GET"])
def get_orders():
    try:
        conn = sqlite3.connect(DB_FILE)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, order_group_id, item, size, quantity, addon, total_amount, timestamp, payment_method
            FROM orders
            ORDER BY id ASC
        """)
        rows = cursor.fetchall()
        conn.close()

        orders_map = {}
        for row in rows:
            gid = row["order_group_id"] or row["id"]
            if gid not in orders_map:
                orders_map[gid] = {
                    "order_group_id": gid,
                    "timestamp": row["timestamp"],
                    "payment_method": row["payment_method"] or "Cash",
                    "items": [],
                    "grand_total": 0
                }
            orders_map[gid]["items"].append({
                "item": row["item"],
                "size": row["size"],
                "quantity": row["quantity"],
                "addon": row["addon"],
                "total": row["total_amount"]
            })
            orders_map[gid]["grand_total"] += row["total_amount"]

        # Sort newest first
        result = sorted(orders_map.values(), key=lambda x: x["timestamp"], reverse=True)

        return jsonify({"status": "success", "orders": result, "count": len(result)})

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ── API: Stats summary ────────────────────────────────────────────────────────
@app.route("/api/stats", methods=["GET"])
def get_stats():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(DISTINCT order_group_id), SUM(total_amount) FROM orders")
        row = cursor.fetchone()
        cursor.execute("SELECT item, COUNT(*) as cnt FROM orders GROUP BY item ORDER BY cnt DESC LIMIT 1")
        top = cursor.fetchone()
        conn.close()
        return jsonify({
            "status": "success",
            "total_orders": row[0] or 0,
            "total_revenue": round(row[1] or 0, 2),
            "top_item": top[0] if top else "—"
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ── API: Clear all orders ─────────────────────────────────────────────────────
@app.route("/api/orders/clear", methods=["POST"])
def clear_orders():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM orders")
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "message": "All order history cleared successfully!"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500





if __name__ == "__main__":
    init_db()
    print("\n✅ Priya's Cafe Backend is running!")
    print("   POS System  → http://127.0.0.1:5000/")
    print("   Orders Dashboard → http://127.0.0.1:5000/orders\n")
    app.run(port=5000, debug=True, use_reloader=False)