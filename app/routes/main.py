from app.services.s3_service import get_image_url
from flask import flash, redirect, url_for
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from pymysql.err import IntegrityError
from flask import Blueprint, jsonify, render_template, request
from flask import Blueprint, jsonify
from database import get_db_connection

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    return jsonify({
        "application": "CloudCart",
        "version": "2.0",
        "message": "Your shopping experience starts here."
    })

from flask import Blueprint, jsonify, render_template
from database import get_db_connection

main_bp = Blueprint("main", __name__)



@main_bp.route("/")
def home():
    connection = None
    search_query = request.args.get("q", "").strip()

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id, name, description, image_key
                FROM categories
                ORDER BY name
            """)
            categories = cursor.fetchall()

            if search_query:
                cursor.execute("""
                    SELECT
                        p.id, p.name, p.description,
                        p.price, p.stock_quantity,
                        p.image_key,
                        c.name AS category_name
                    FROM products p
                    LEFT JOIN categories c ON p.category_id = c.id
                    WHERE p.status = 'active'
                    AND p.stock_quantity > 0
                    AND (
                        p.name LIKE %s
                        OR p.description LIKE %s
                        OR c.name LIKE %s
                    )
                    ORDER BY p.created_at DESC
                """, (
                    f"%{search_query}%",
                    f"%{search_query}%",
                    f"%{search_query}%"
                ))
            else:
                cursor.execute("""
                    SELECT
                        p.id, p.name, p.description,
                        p.price, p.stock_quantity,
                        p.image_key,
                        c.name AS category_name
                    FROM products p
                    LEFT JOIN categories c ON p.category_id = c.id
                    WHERE p.status = 'active'
                    AND p.stock_quantity > 0
                    ORDER BY p.created_at DESC
                """)

            products = cursor.fetchall()
        for product in products:
            	product["image_url"] = get_image_url(product.get("image_key"))

        return render_template(
            "index.html",
            categories=categories,
            products=products,
            search_query=search_query
        )

    finally:
        if connection:
            connection.close()


@main_bp.route("/health")
def health():
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 AS database_status")
            result = cursor.fetchone()

        return jsonify({
            "status": "healthy",
            "application": "CloudCart",
            "database": "connected",
            "database_status": result["database_status"]
        }), 200

    except Exception:
        return jsonify({
            "status": "unhealthy",
            "database": "connection_failed"
        }), 503

    finally:
        if connection:
            connection.close()

@main_bp.route("/product/<int:product_id>")
def product_detail(product_id):
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    p.id,
                    p.name,
                    p.description,
                    p.price,
                    p.stock_quantity,
                    p.image_key,
                    c.name AS category_name
                FROM products p
                LEFT JOIN categories c
                    ON p.category_id = c.id
                WHERE p.id = %s
                  AND p.status = 'active'
            """, (product_id,))

            product = cursor.fetchone()

        if not product:
            return render_template("404.html"), 404
        product["image_url"] = get_image_url(product.get("image_key"))
        return render_template(
            "product.html",
            product=product
        )

    finally:
        if connection:
            connection.close()

@main_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not full_name or not email or not password:
            flash("All fields are required.", "error")
            return render_template("register.html")

        if len(password) < 12:
            flash("Password must contain at least 12 characters.", "error")
            return render_template("register.html")

        password_hash = generate_password_hash(password)

        connection = None

        try:
            connection = get_db_connection()

            with connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO users
                    (full_name, email, password_hash, role, status)
                    VALUES (%s, %s, %s, 'customer', 'active')
                """, (full_name, email, password_hash))

                user_id = cursor.lastrowid

            connection.commit()

            from app.models import load_user_by_id
            user = load_user_by_id(user_id)

            login_user(user)

            return redirect(url_for("main.home"))

        except IntegrityError:
            if connection:
                connection.rollback()

            flash("An account with this email already exists.", "error")

        except Exception:
            if connection:
                connection.rollback()

            flash("Registration could not be completed.", "error")

        finally:
            if connection:
                connection.close()

    return render_template("register.html")


@main_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = None

        try:
            connection = get_db_connection()

            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT id, full_name, email,
                           password_hash, role, status
                    FROM users
                    WHERE email = %s
                """, (email,))

                user_data = cursor.fetchone()

            if (
                user_data
                and user_data["status"] == "active"
                and check_password_hash(
                    user_data["password_hash"], password
                )
            ):
                from app.models import User

                user = User(user_data)
                login_user(user)

                return redirect(url_for("main.home"))

            flash("Invalid email or password.", "error")

        finally:
            if connection:
                connection.close()

    return render_template("login.html")


@main_bp.route("/account")
@login_required
def account():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id, full_name, email, phone, created_at
                FROM users
                WHERE id = %s
            """, (current_user.id,))
            profile = cursor.fetchone()

            cursor.execute("""
                SELECT id, final_amount, currency, order_status, created_at
                FROM orders
                WHERE user_id = %s
                ORDER BY created_at DESC
            """, (current_user.id,))
            orders = cursor.fetchall()

            cursor.execute("""
                SELECT id, full_name, phone, address_line1,
                       address_line2, city, state, postal_code,
                       country, is_default
                FROM addresses
                WHERE user_id = %s
                ORDER BY is_default DESC, created_at DESC
            """, (current_user.id,))
            addresses = cursor.fetchall()

            cursor.execute("""
                SELECT wi.id, wi.product_id, p.name, p.price,
                       p.image_key, p.status
                FROM wishlist_items wi
                JOIN products p ON p.id = wi.product_id
                WHERE wi.user_id = %s
                ORDER BY wi.created_at DESC
            """, (current_user.id,))
            wishlist = cursor.fetchall()

            for item in wishlist:
                item["image_url"] = (
                    get_image_url(item["image_key"])
                    if item.get("image_key") else None
                )

        return render_template(
            "account.html",
            profile=profile,
            orders=orders,
            addresses=addresses,
            wishlist=wishlist
        )

    finally:
        connection.close()


@main_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("main.home"))
