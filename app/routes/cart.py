from app.services.s3_service import get_image_url
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from database import get_db_connection

cart_bp = Blueprint("cart", __name__, url_prefix="/cart")


@cart_bp.route("/")
@login_required
def view_cart():
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    ci.id,
                    ci.quantity,
                    p.id AS product_id,
                    p.name,
                    p.price,
                    p.stock_quantity,
                    p.image_key,
                    (ci.quantity * p.price) AS subtotal
                FROM cart_items ci
                JOIN products p ON ci.product_id = p.id
                WHERE ci.user_id = %s
                ORDER BY ci.created_at DESC
            """, (current_user.id,))

            items = cursor.fetchall()
            for item in items:
                item["image_url"] = get_image_url(item.get("image_key"))

        total = sum(item["subtotal"] for item in items)

        return render_template(
            "cart.html",
            items=items,
            total=total
        )

    finally:
        if connection:
            connection.close()


@cart_bp.route("/add", methods=["POST"])
@login_required
def add_to_cart():
    product_id = request.form.get("product_id", type=int)
    quantity = request.form.get("quantity", default=1, type=int)

    if not product_id or not quantity or quantity < 1:
        flash("Invalid product or quantity.", "error")
        return redirect(url_for("main.home"))

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id, stock_quantity, status
                FROM products
                WHERE id = %s
                FOR UPDATE
            """, (product_id,))

            product = cursor.fetchone()

            if not product or product["status"] != "active":
                connection.rollback()
                flash("Product is unavailable.", "error")
                return redirect(url_for("main.home"))

            if quantity > product["stock_quantity"]:
                connection.rollback()
                flash("Requested quantity exceeds available stock.", "error")
                return redirect(url_for("main.product_detail", product_id=product_id))

            cursor.execute("""
                SELECT id, quantity
                FROM cart_items
                WHERE user_id = %s AND product_id = %s
                FOR UPDATE
            """, (current_user.id, product_id))

            existing = cursor.fetchone()

            new_quantity = quantity

            if existing:
                new_quantity += existing["quantity"]

            if new_quantity > product["stock_quantity"]:
                connection.rollback()
                flash("Not enough stock available.", "error")
                return redirect(url_for("main.product_detail", product_id=product_id))

            cursor.execute("""
                INSERT INTO cart_items (user_id, product_id, quantity)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE quantity = %s
            """, (
                current_user.id,
                product_id,
                new_quantity,
                new_quantity
            ))

        connection.commit()
        flash("Product added to your cart.", "success")

        return redirect(url_for("cart.view_cart"))

    except Exception:
        if connection:
            connection.rollback()

        flash("Unable to add product to cart.", "error")
        return redirect(url_for("main.home"))

    finally:
        if connection:
            connection.close()


@cart_bp.route("/update/<int:item_id>", methods=["POST"])
@login_required
def update_cart(item_id):
    quantity = request.form.get("quantity", type=int)

    if not quantity or quantity < 1:
        flash("Invalid quantity.", "error")
        return redirect(url_for("cart.view_cart"))

    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT ci.id, p.stock_quantity
                FROM cart_items ci
                JOIN products p ON ci.product_id = p.id
                WHERE ci.id = %s AND ci.user_id = %s
                FOR UPDATE
            """, (item_id, current_user.id))

            item = cursor.fetchone()

            if not item:
                flash("Cart item not found.", "error")

            elif quantity > item["stock_quantity"]:
                flash("Requested quantity exceeds available stock.", "error")

            else:
                cursor.execute("""
                    UPDATE cart_items
                    SET quantity = %s
                    WHERE id = %s AND user_id = %s
                """, (quantity, item_id, current_user.id))

                flash("Cart updated successfully.", "success")

        connection.commit()
        return redirect(url_for("cart.view_cart"))

    except Exception:
        if connection:
            connection.rollback()

        flash("Unable to update cart.", "error")
        return redirect(url_for("cart.view_cart"))

    finally:
        if connection:
            connection.close()


@cart_bp.route("/remove/<int:item_id>", methods=["POST"])
@login_required
def remove_cart_item(item_id):
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                DELETE FROM cart_items
                WHERE id = %s AND user_id = %s
            """, (item_id, current_user.id))

        connection.commit()
        flash("Product removed from cart.", "success")

    except Exception:
        if connection:
            connection.rollback()

        flash("Unable to remove product.", "error")

    finally:
        if connection:
            connection.close()

    return redirect(url_for("cart.view_cart"))
