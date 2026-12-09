from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)
from database import get_db_connection
from app.utils.decorators import admin_required
from pymysql.err import IntegrityError

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# ADMIN DASHBOARD
@admin_bp.route("/")
@admin_required
def dashboard():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM products")
            total_products = cursor.fetchone()["total"]

            cursor.execute("SELECT COUNT(*) AS total FROM categories")
            total_categories = cursor.fetchone()["total"]

            cursor.execute("SELECT COUNT(*) AS total FROM orders")
            total_orders = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM users
                WHERE role = 'customer'
            """)
            total_customers = cursor.fetchone()["total"]

        return render_template(
            "admin/dashboard.html",
            total_products=total_products,
            total_categories=total_categories,
            total_orders=total_orders,
            total_customers=total_customers
        )
    finally:
        connection.close()


# VIEW CATEGORIES
@admin_bp.route("/categories")
@admin_required
def categories():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    c.id,
                    c.name,
                    c.description,
                    COUNT(p.id) AS product_count
                FROM categories c
                LEFT JOIN products p ON p.category_id = c.id
                GROUP BY c.id, c.name, c.description
                ORDER BY c.name
            """)
            categories = cursor.fetchall()

        return render_template(
            "admin/categories.html",
            categories=categories
        )
    finally:
        connection.close()


# ADD CATEGORY
@admin_bp.route("/categories/add", methods=["GET", "POST"])
@admin_required
def add_category():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()

        if not name:
            flash("Category name is required.", "error")
            return render_template("admin/category_form.html")

        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO categories (name, description)
                    VALUES (%s, %s)
                """, (name, description or None))

            connection.commit()
            flash("Category added successfully.", "success")
            return redirect(url_for("admin.categories"))

        except IntegrityError:
            connection.rollback()
            flash("A category with this name already exists.", "error")

        finally:
            connection.close()

    return render_template("admin/category_form.html")


# EDIT CATEGORY
@admin_bp.route(
    "/categories/<int:category_id>/edit",
    methods=["GET", "POST"]
)
@admin_required
def edit_category(category_id):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM categories WHERE id = %s",
                (category_id,)
            )
            category = cursor.fetchone()

        if not category:
            abort(404)

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()

            if not name:
                flash("Category name is required.", "error")
                return render_template(
                    "admin/category_form.html",
                    category=category
                )

            try:
                with connection.cursor() as cursor:
                    cursor.execute("""
                        UPDATE categories
                        SET name = %s, description = %s
                        WHERE id = %s
                    """, (name, description or None, category_id))

                connection.commit()
                flash("Category updated successfully.", "success")
                return redirect(url_for("admin.categories"))

            except IntegrityError:
                connection.rollback()
                flash("Another category already uses this name.", "error")

        return render_template(
            "admin/category_form.html",
            category=category
        )

    finally:
        connection.close()


# DELETE CATEGORY
@admin_bp.route(
    "/categories/<int:category_id>/delete",
    methods=["POST"]
)
@admin_required
def delete_category(category_id):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM categories WHERE id = %s",
                (category_id,)
            )

            if not cursor.fetchone():
                abort(404)

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM products
                WHERE category_id = %s
            """, (category_id,))

            product_count = cursor.fetchone()["total"]

            if product_count > 0:
                flash(
                    "Cannot delete this category because products are assigned to it.",
                    "error"
                )
                return redirect(url_for("admin.categories"))

            cursor.execute(
                "DELETE FROM categories WHERE id = %s",
                (category_id,)
            )

        connection.commit()
        flash("Category deleted successfully.", "success")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return redirect(url_for("admin.categories"))

# ==============================
# PRODUCT MANAGEMENT
# ==============================

from decimal import Decimal, InvalidOperation
from flask import current_app
from app.services.s3_service import (
    upload_product_image,
    delete_product_image,
    get_image_url
)


# VIEW PRODUCTS
@admin_bp.route("/products")
@admin_required
def products():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    p.id,
                    p.name,
                    p.description,
                    p.price,
                    p.stock_quantity,
                    p.image_key,
                    p.status,
                    c.name AS category_name
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                ORDER BY p.created_at DESC
            """)
            product_list = cursor.fetchall()

        for product in product_list:
            product["image_url"] = get_image_url(product["image_key"])

        return render_template(
            "admin/products.html",
            products=product_list
        )

    finally:
        connection.close()


# ADD PRODUCT
@admin_bp.route("/products/add", methods=["GET", "POST"])
@admin_required
def add_product():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, name FROM categories ORDER BY name")
            categories = cursor.fetchall()

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            category_id = request.form.get("category_id")
            price_input = request.form.get("price", "").strip()
            stock_input = request.form.get("stock_quantity", "").strip()
            image = request.files.get("image")

            try:
                price = Decimal(price_input)
                stock = int(stock_input)

                if not name or price < 0 or stock < 0:
                    raise ValueError("Invalid product information.")

                if not price.is_finite() or len(price.as_tuple().digits) > 10:
                    raise ValueError("Invalid price.")

                if price > Decimal("99999999.99"):
                    raise ValueError("Price is too high.")

                if not category_id:
                    raise ValueError("Please select a category.")

                category_id = int(category_id)

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT id FROM categories WHERE id = %s",
                        (category_id,)
                    )
                    if not cursor.fetchone():
                        raise ValueError("Selected category does not exist.")

                image_key = None

                if image and image.filename:
                    image_key = upload_product_image(image)

                try:
                    with connection.cursor() as cursor:
                        cursor.execute("""
                            INSERT INTO products
                            (
                                category_id, name, description,
                                price, stock_quantity, image_key, status
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, 'active')
                        """, (
                            category_id,
                            name,
                            description or None,
                            price,
                            stock,
                            image_key
                        ))

                    connection.commit()

                except Exception:
                    connection.rollback()

                    if image_key:
                        delete_product_image(image_key)

                    raise

                flash("Product added successfully.", "success")
                return redirect(url_for("admin.products"))

            except (ValueError, InvalidOperation) as error:
                flash(str(error), "error")

        return render_template(
            "admin/product_form.html",
            categories=categories,
            product=None
        )

    finally:
        connection.close()


# EDIT PRODUCT
@admin_bp.route(
    "/products/<int:product_id>/edit",
    methods=["GET", "POST"]
)
@admin_required
def edit_product(product_id):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM products WHERE id = %s",
                (product_id,)
            )
            product = cursor.fetchone()

            if not product:
                abort(404)

            cursor.execute("SELECT id, name FROM categories ORDER BY name")
            categories = cursor.fetchall()

        if request.method == "POST":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            category_id = request.form.get("category_id")
            price_input = request.form.get("price", "").strip()
            stock_input = request.form.get("stock_quantity", "").strip()
            status = request.form.get("status")
            image = request.files.get("image")

            try:
                price = Decimal(price_input)
                stock = int(stock_input)
                category_id = int(category_id)

                if (
                    not name
                    or not price.is_finite()
                    or price < 0
                    or price > Decimal("99999999.99")
                    or len(price.as_tuple().digits) > 10
                    or stock < 0
                    or status not in ("active", "inactive")
                ):
                    raise ValueError("Invalid product information.")

                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT id FROM categories WHERE id = %s",
                        (category_id,)
                    )
                    if not cursor.fetchone():
                        raise ValueError("Selected category does not exist.")

                new_image_key = None

                if image and image.filename:
                    new_image_key = upload_product_image(image)

                image_key = new_image_key or product["image_key"]

                try:
                    with connection.cursor() as cursor:
                        cursor.execute("""
                            UPDATE products
                            SET category_id = %s,
                                name = %s,
                                description = %s,
                                price = %s,
                                stock_quantity = %s,
                                image_key = %s,
                                status = %s
                            WHERE id = %s
                        """, (
                            category_id,
                            name,
                            description or None,
                            price,
                            stock,
                            image_key,
                            status,
                            product_id
                        ))

                    connection.commit()

                except Exception:
                    connection.rollback()

                    if new_image_key:
                        delete_product_image(new_image_key)

                    raise

                if new_image_key and product["image_key"]:
                    delete_product_image(product["image_key"])

                flash("Product updated successfully.", "success")
                return redirect(url_for("admin.products"))

            except (ValueError, InvalidOperation) as error:
                flash(str(error), "error")

        if product.get("image_key"):
            product["image_url"] = get_image_url(product["image_key"])

        return render_template(
            "admin/product_form.html",
            categories=categories,
            product=product
        )

    finally:
        connection.close()


# DELETE PRODUCT
@admin_bp.route(
    "/products/<int:product_id>/delete",
    methods=["POST"]
)
@admin_required
def delete_product(product_id):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT image_key FROM products WHERE id = %s",
                (product_id,)
            )
            product = cursor.fetchone()

            if not product:
                abort(404)

            cursor.execute(
                "DELETE FROM products WHERE id = %s",
                (product_id,)
            )

        connection.commit()

        if product["image_key"]:
            delete_product_image(product["image_key"])

        flash("Product deleted successfully.", "success")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return redirect(url_for("admin.products"))
# ==============================
# ORDER MANAGEMENT
# ==============================

@admin_bp.route("/orders")
@admin_required
def orders():
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    o.id,
                    o.user_id,
                    u.full_name AS customer_name,
                    o.total_amount,
                    o.final_amount,
                    o.order_status,
                    o.created_at,
                    p.payment_method,
                    p.payment_status
                FROM orders o
                JOIN users u ON o.user_id = u.id
                LEFT JOIN payments p ON p.order_id = o.id
                ORDER BY o.created_at DESC
            """)

            order_list = cursor.fetchall()

        return render_template(
            "admin/orders.html",
            orders=order_list
        )

    finally:
        connection.close()

# VIEW ORDER DETAILS
@admin_bp.route("/orders/<int:order_id>")
@admin_required
def order_details(order_id):
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    o.id,
                    o.user_id,
                    o.address_id,
                    o.total_amount,
                    o.discount_amount,
                    o.final_amount,
                    o.currency,
                    o.order_status,
                    o.created_at,
                    u.full_name AS customer_name,
                    u.email AS customer_email,
                    a.full_name AS recipient_name,
                    a.phone,
                    a.address_line1,
                    a.address_line2,
                    a.city,
                    a.state,
                    a.postal_code,
                    a.country
                FROM orders o
                JOIN users u ON o.user_id = u.id
                LEFT JOIN addresses a ON o.address_id = a.id
                    AND a.user_id = o.user_id
                WHERE o.id = %s
            """, (order_id,))

            order = cursor.fetchone()

            if not order:
                abort(404)

            cursor.execute("""
                SELECT
                    product_name,
                    quantity,
                    unit_price,
                    subtotal
                FROM order_items
                WHERE order_id = %s
                ORDER BY id
            """, (order_id,))

            items = cursor.fetchall()

            cursor.execute("""
                SELECT
                    payment_method,
                    payment_status,
                    amount,
                    transaction_reference,
                    created_at
                FROM payments
                WHERE order_id = %s
                ORDER BY id DESC
            """, (order_id,))

            payments = cursor.fetchall()

        return render_template(
            "admin/order_details.html",
            order=order,
            items=items,
            payments=payments
        )

    finally:
        connection.close()
# UPDATE ORDER STATUS
@admin_bp.route(
    "/orders/<int:order_id>/status",
    methods=["POST"]
)
@admin_required
def update_order_status(order_id):
    allowed_transitions = {
        "pending": {"confirmed", "cancelled"},
        "confirmed": {"processing", "cancelled"},
        "processing": {"shipped", "cancelled"},
        "shipped": {"delivered"},
        "delivered": set(),
        "cancelled": set()
    }

    new_status = request.form.get("order_status", "").strip().lower()
    connection = get_db_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id, order_status
                FROM orders
                WHERE id = %s
                FOR UPDATE
            """, (order_id,))

            order = cursor.fetchone()

            if not order:
                abort(404)

            current_status = order["order_status"]

            if new_status not in allowed_transitions.get(current_status, set()):
                flash("Invalid order status transition.", "error")
                return redirect(
                    url_for("admin.order_details", order_id=order_id)
                )

            if new_status == "cancelled":
                cursor.execute("""
                    SELECT product_id, quantity
                    FROM order_items
                    WHERE order_id = %s
                      AND product_id IS NOT NULL
                    ORDER BY product_id
                    FOR UPDATE
                """, (order_id,))

                order_items = cursor.fetchall()

                for item in order_items:
                    cursor.execute("""
                        UPDATE products
                        SET stock_quantity = stock_quantity + %s
                        WHERE id = %s
                    """, (
                        item["quantity"],
                        item["product_id"]
                    ))

            cursor.execute("""
                UPDATE orders
                SET order_status = %s
                WHERE id = %s
            """, (new_status, order_id))

        connection.commit()

        if new_status == "cancelled":
            flash(
                "Order cancelled and available product stock restored.",
                "success"
            )
        else:
            flash("Order status updated successfully.", "success")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return redirect(url_for("admin.order_details", order_id=order_id))
