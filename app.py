
import csv
import io

from flask import (
    Flask, render_template, request, redirect,
    session, flash, Response
)
from database import get_connection, init_db
from werkzeug.security import check_password_hash
from datetime import datetime, date
from html import escape

app = Flask(__name__, template_folder="template")
app.secret_key = "greenleaf-development-key"

init_db()


# ---------------- HOME ----------------

@app.route("/")
def home():
    if "user_id" not in session:
        return render_template("login.html")

    return render_template(
        "dashboard.html",
        username=session["username"],
        role=session["role"]
    )


# ---------------- LOGIN ----------------

@app.route("/login", methods=["POST"])
def login():
    username = request.form["username"].strip()
    password = request.form["password"]

    connection = get_connection()

    user = connection.execute(
        "SELECT * FROM users WHERE username = ?",
        (username,)
    ).fetchone()

    connection.close()

    if user and check_password_hash(user["password_hash"], password):
        session["user_id"] = user["user_id"]
        session["username"] = user["username"]
        session["role"] = user["role"]

        return redirect("/")

    return render_template(
        "login.html",
        error="Invalid username or password"
    )


# ---------------- PRODUCT MANAGEMENT ----------------

@app.route("/products")
def products():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    product_list = connection.execute("""
        SELECT * FROM products
        ORDER BY product_id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "products.html",
        products=product_list
    )


@app.route("/add_product", methods=["POST"])
def add_product():
    if "user_id" not in session:
        return redirect("/")

    if session["role"] != "admin":
        return "Admin access required", 403

    connection = None

    try:
        name = request.form["name"].strip()
        category = request.form["category"].strip()
        price = float(request.form["unit_price"])
        stock = int(request.form["stock_qty"])
        reorder = int(request.form["reorder_level"])
        expiry = request.form.get("expiry_date") or None

        if not name or not category:
            raise ValueError

        if price < 0 or stock < 0 or reorder < 0:
            raise ValueError

        if expiry:
            date.fromisoformat(expiry)

        connection = get_connection()

        connection.execute("""
            INSERT INTO products
            (name, category, unit_price, stock_qty,
             reorder_level, expiry_date)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, category, price, stock, reorder, expiry))

        connection.commit()
        flash("Product added successfully!")

    except (ValueError, TypeError):
        flash("Please enter valid product details.")

    finally:
        if connection:
            connection.close()

    return redirect("/products")


@app.route("/edit_product/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):
    if "user_id" not in session:
        return redirect("/")

    if session["role"] != "admin":
        return "Admin access required", 403

    connection = get_connection()

    product = connection.execute("""
        SELECT * FROM products
        WHERE product_id = ?
    """, (product_id,)).fetchone()

    if not product:
        connection.close()
        return "Product not found", 404

    if request.method == "POST":
        try:
            name = request.form["name"].strip()
            category = request.form["category"].strip()
            price = float(request.form["unit_price"])
            stock = int(request.form["stock_qty"])
            reorder = int(request.form["reorder_level"])
            expiry = request.form.get("expiry_date") or None

            if not name or not category:
                raise ValueError

            if price < 0 or stock < 0 or reorder < 0:
                raise ValueError

            if expiry:
                date.fromisoformat(expiry)

            connection.execute("""
                UPDATE products
                SET name=?, category=?, unit_price=?,
                    stock_qty=?, reorder_level=?, expiry_date=?
                WHERE product_id=?
            """, (
                name, category, price,
                stock, reorder, expiry, product_id
            ))

            connection.commit()
            connection.close()

            flash("Product updated successfully!")
            return redirect("/products")

        except (ValueError, TypeError):
            flash("Please enter valid product details.")

    connection.close()

    return render_template(
        "edit_product.html",
        product=product
    )


@app.route("/delete_product/<int:product_id>", methods=["POST"])
def delete_product(product_id):
    if "user_id" not in session:
        return redirect("/")

    if session["role"] != "admin":
        return "Admin access required", 403

    connection = get_connection()

    try:
        connection.execute("""
            DELETE FROM products
            WHERE product_id = ?
        """, (product_id,))

        connection.commit()
        flash("Product deleted successfully!")

    except Exception:
        connection.rollback()
        flash("Cannot delete product because it may be linked to sales.")

    finally:
        connection.close()

    return redirect("/products")


# ---------------- SALES AND BILLING ----------------

@app.route("/sales")
def sales():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    product_list = connection.execute("""
        SELECT * FROM products
        WHERE stock_qty > 0
        ORDER BY name
    """).fetchall()

    sales_list = connection.execute("""
        SELECT sales.*, users.username
        FROM sales
        JOIN users ON sales.user_id = users.user_id
        ORDER BY sales.sale_id DESC
        LIMIT 20
    """).fetchall()

    connection.close()

    return render_template(
        "sales.html",
        products=product_list,
        sales=sales_list
    )


@app.route("/create_sale", methods=["POST"])
def create_sale():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    try:
        product_id = int(request.form["product_id"])
        quantity = int(request.form["quantity"])

        if quantity <= 0:
            raise ValueError

        connection.execute("BEGIN IMMEDIATE")

        product = connection.execute("""
            SELECT * FROM products
            WHERE product_id = ?
        """, (product_id,)).fetchone()

        if not product:
            raise ValueError

        if product["stock_qty"] < quantity:
            connection.rollback()
            flash("Not enough stock available!")
            return redirect("/sales")

        total_amount = product["unit_price"] * quantity

        current_time = datetime.now()

        sale_date = current_time.strftime("%Y-%m-%d")
        sale_time = current_time.strftime("%H:%M:%S")

        cursor = connection.execute("""
            INSERT INTO sales
            (sale_date, sale_time, user_id, total_amount)
            VALUES (?, ?, ?, ?)
        """, (
            sale_date,
            sale_time,
            session["user_id"],
            total_amount
        ))

        sale_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO sale_items
            (sale_id, product_id, quantity, price)
            VALUES (?, ?, ?, ?)
        """, (
            sale_id,
            product_id,
            quantity,
            product["unit_price"]
        ))

        connection.execute("""
            UPDATE products
            SET stock_qty = stock_qty - ?
            WHERE product_id = ?
        """, (quantity, product_id))

        connection.commit()

        flash(
            f"Sale completed! Total amount: Rs. {total_amount:.2f}"
        )

    except (ValueError, TypeError):
        connection.rollback()
        flash("Please select a valid product and quantity.")

    except Exception:
        connection.rollback()
        flash("Something went wrong. Please try again.")

    finally:
        connection.close()

    return redirect("/sales")


# ---------------- REPORTS AND ANALYTICS ----------------

@app.route("/reports")
def reports():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    total_products = connection.execute("""
        SELECT COUNT(*) FROM products
    """).fetchone()[0]

    total_sales = connection.execute("""
        SELECT COUNT(*) FROM sales
    """).fetchone()[0]

    total_revenue = connection.execute("""
        SELECT COALESCE(SUM(total_amount), 0)
        FROM sales
    """).fetchone()[0]

    low_stock_count = connection.execute("""
        SELECT COUNT(*) FROM products
        WHERE stock_qty <= reorder_level
    """).fetchone()[0]

    low_stock_products = connection.execute("""
        SELECT * FROM products
        WHERE stock_qty <= reorder_level
        ORDER BY stock_qty ASC
    """).fetchall()

    category_data = connection.execute("""
        SELECT products.category,
               SUM(sale_items.quantity * sale_items.price) AS revenue
        FROM sale_items
        JOIN products
        ON sale_items.product_id = products.product_id
        GROUP BY products.category
        ORDER BY revenue DESC
    """).fetchall()

    daily_sales = connection.execute("""
        SELECT sale_date,
               COUNT(*) AS total_sales,
               SUM(total_amount) AS total_revenue
        FROM sales
        GROUP BY sale_date
        ORDER BY sale_date DESC
    """).fetchall()

    connection.close()

    category_list = [dict(row) for row in category_data]

    if category_list:
        max_revenue = max(
            float(item["revenue"]) for item in category_list
        )

        chart_parts = [
            '<div style="padding:15px;">'
        ]

        for item in category_list:
            category_name = escape(str(item["category"]))
            revenue = float(item["revenue"])

            if max_revenue > 0:
                bar_width = (revenue / max_revenue) * 100
            else:
                bar_width = 0

            chart_parts.append(f"""
                <div style="margin-bottom:20px;">
                    <div style="display:flex; justify-content:space-between;
                                margin-bottom:6px;">
                        <strong>{category_name}</strong>
                        <strong>₹{revenue:,.2f}</strong>
                    </div>

                    <div style="background:#e5eee7;
                                width:100%; height:24px;
                                border-radius:5px; overflow:hidden;">

                        <div style="background:#198754;
                                    width:{bar_width:.2f}%;
                                    height:24px; border-radius:5px;">
                        </div>

                    </div>
                </div>
            """)

        chart_parts.append("</div>")

        category_chart = "".join(chart_parts)

    else:
        category_chart = "<p>No category sales data available yet.</p>"

    return render_template(
        "reports.html",
        total_products=total_products,
        total_sales=total_sales,
        total_revenue=total_revenue,
        low_stock_count=low_stock_count,
        low_stock_products=low_stock_products,
        daily_sales=daily_sales,
        category_chart=category_chart
    )


# ---------------- CSV MANAGEMENT PAGE ----------------

@app.route("/csv")
def csv_management():
    if "user_id" not in session:
        return redirect("/")

    return render_template("csv.html")


# ---------------- EXPORT PRODUCTS CSV ----------------

@app.route("/export_products")
def export_products():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    products_list = connection.execute("""
        SELECT product_id, name, category, unit_price,
               stock_qty, reorder_level, expiry_date
        FROM products
        ORDER BY product_id
    """).fetchall()

    connection.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "product_id", "name", "category",
        "unit_price", "stock_qty",
        "reorder_level", "expiry_date"
    ])

    for product in products_list:
        writer.writerow([
            product["product_id"],
            product["name"],
            product["category"],
            product["unit_price"],
            product["stock_qty"],
            product["reorder_level"],
            product["expiry_date"]
        ])

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=greenleaf_products.csv"
        }
    )


# ---------------- EXPORT SALES CSV ----------------

@app.route("/export_sales")
def export_sales():
    if "user_id" not in session:
        return redirect("/")

    connection = get_connection()

    sales_list = connection.execute("""
        SELECT
            sales.sale_id,
            sales.sale_date,
            sales.sale_time,
            users.username,
            products.name AS product_name,
            products.category,
            sale_items.quantity,
            sale_items.price,
            (sale_items.quantity * sale_items.price) AS line_total,
            sales.total_amount
        FROM sales
        JOIN users ON sales.user_id = users.user_id
        JOIN sale_items ON sales.sale_id = sale_items.sale_id
        JOIN products ON sale_items.product_id = products.product_id
        ORDER BY sales.sale_id DESC
    """).fetchall()

    connection.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "sale_id", "sale_date", "sale_time",
        "username", "product_name", "category",
        "quantity", "price", "line_total", "total_amount"
    ])

    for sale in sales_list:
        writer.writerow([
            sale["sale_id"],
            sale["sale_date"],
            sale["sale_time"],
            sale["username"],
            sale["product_name"],
            sale["category"],
            sale["quantity"],
            sale["price"],
            sale["line_total"],
            sale["total_amount"]
        ])

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=greenleaf_sales.csv"
        }
    )


# ---------------- IMPORT PRODUCTS CSV ----------------

@app.route("/import_products", methods=["POST"])
def import_products():
    if "user_id" not in session:
        return redirect("/")

    if session["role"] != "admin":
        return "Admin access required", 403

    file = request.files.get("file")

    if not file or file.filename == "":
        flash("Please select a CSV file.")
        return redirect("/csv")

    if not file.filename.lower().endswith(".csv"):
        flash("Only CSV files are allowed.")
        return redirect("/csv")

    connection = None

    try:
        content = file.stream.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(content))

        required_columns = {
            "name", "category", "unit_price",
            "stock_qty", "reorder_level", "expiry_date"
        }

        if not reader.fieldnames:
            raise ValueError("CSV file is empty.")

        if not required_columns.issubset(set(reader.fieldnames)):
            raise ValueError("CSV columns are missing or incorrect.")

        connection = get_connection()

        imported_count = 0

        for row in reader:
            name = (row.get("name") or "").strip()
            category = (row.get("category") or "").strip()

            if not name or not category:
                raise ValueError("Product name and category are required.")

            price = float(row["unit_price"])
            stock = int(row["stock_qty"])
            reorder = int(row["reorder_level"])
            expiry = (row.get("expiry_date") or "").strip() or None

            if price < 0 or stock < 0 or reorder < 0:
                raise ValueError("Invalid negative values found.")

            if expiry:
                date.fromisoformat(expiry)

            connection.execute("""
                INSERT INTO products
                (name, category, unit_price, stock_qty,
                 reorder_level, expiry_date)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                name, category, price,
                stock, reorder, expiry
            ))

            imported_count += 1

        if imported_count == 0:
            raise ValueError("No product records found in CSV.")

        connection.commit()

        flash(f"{imported_count} products imported successfully!")

    except (ValueError, TypeError, UnicodeDecodeError) as error:
        if connection:
            connection.rollback()

        flash(f"CSV import failed: {error}")

    except Exception:
        if connection:
            connection.rollback()

        flash("Something went wrong while importing CSV.")

    finally:
        if connection:
            connection.close()

    return redirect("/csv")


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ---------------- RUN APPLICATION ----------------

if __name__ == "__main__":
    app.run(debug=True)
