
import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent / "greenleaf.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    connection = get_connection()

    connection.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin', 'cashier'))
    );

    CREATE TABLE IF NOT EXISTS products (
        product_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        unit_price REAL NOT NULL CHECK(unit_price >= 0),
        stock_qty INTEGER NOT NULL DEFAULT 0 CHECK(stock_qty >= 0),
        reorder_level INTEGER NOT NULL DEFAULT 5,
        expiry_date TEXT
    );

    CREATE TABLE IF NOT EXISTS suppliers (
        supplier_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        phone TEXT,
        email TEXT
    );

    CREATE TABLE IF NOT EXISTS sales (
        sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_date TEXT NOT NULL,
        sale_time TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        total_amount REAL NOT NULL,
        FOREIGN KEY(user_id) REFERENCES users(user_id)
    );

    CREATE TABLE IF NOT EXISTS sale_items (
        sale_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sale_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity > 0),
        price REAL NOT NULL,
        FOREIGN KEY(sale_id) REFERENCES sales(sale_id),
        FOREIGN KEY(product_id) REFERENCES products(product_id)
    );
    """)

    connection.execute("""
        INSERT OR IGNORE INTO users
        (username, password_hash, role)
        VALUES (?, ?, ?)
    """, (
        "admin",
        generate_password_hash("Admin@123"),
        "admin"
    ))

    connection.execute("""
        INSERT OR IGNORE INTO users
        (username, password_hash, role)
        VALUES (?, ?, ?)
    """, (
        "cashier",
        generate_password_hash("Cashier@123"),
        "cashier"
    ))

    connection.commit()
    connection.close()


if __name__ == "__main__":
    init_db()
    print("GreenLeaf database created successfully!")
