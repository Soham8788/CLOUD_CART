from app.services.lambda_service import notify_order_created
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from database import get_db_connection
from decimal import Decimal, InvalidOperation
from uuid import uuid4

checkout_bp = Blueprint("checkout", __name__, url_prefix="/checkout")


@checkout_bp.route("/", methods=["GET", "POST"])
@login_required
def checkout():
    connection = None

    try:
        connection = get_db_connection()

        if request.method == "GET":
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT *
                    FROM addresses
                    WHERE user_id = %s
                    ORDER BY is_default DESC, created_at DESC
                """, (current_user.id,))
                addresses = cursor.fetchall()

                cursor.execute("""
                    SELECT ci.id AS cart_item_id, ci.quantity,
                           p.id AS product_id, p.name, p.price,
                           p.stock_quantity, p.status,
                           (ci.quantity * p.price) AS subtotal
                    FROM cart_items ci
                    JOIN products p ON ci.product_id = p.id
                    WHERE ci.user_id = %s
                    ORDER BY ci.created_at DESC
                """, (current_user.id,))
                items = cursor.fetchall()

            if not items:
                flash("Your cart is empty.", "error")
                return redirect(url_for("cart.view_cart"))

            if not addresses:
                flash("Please add a delivery address first.", "info")
                return redirect(url_for("checkout.add_address"))

            total = sum(
                (Decimal(str(item["subtotal"])) for item in items),
                Decimal("0.00")
            )

            return render_template(
                "checkout.html",
                addresses=addresses,
                items=items,
                total=total
            )

        # POST: place the order inside one database transaction
        address_id = request.form.get("address_id", type=int)
        payment_method = request.form.get("payment_method")

        if not address_id:
            flash("Please select a delivery address.", "error")
            return redirect(url_for("checkout.checkout"))

        allowed_methods = {"UPI", "CARD", "NET_BANKING", "COD"}

        if payment_method not in allowed_methods:
            flash("Please select a valid payment method.", "error")
            return redirect(url_for("checkout.checkout"))

        with connection.cursor() as cursor:

            # Verify and lock the customer's selected address
            cursor.execute("""
                SELECT id
                FROM addresses
                WHERE id = %s AND user_id = %s
                FOR UPDATE
            """, (address_id, current_user.id))

            if not cursor.fetchone():
                connection.rollback()
                flash("Invalid delivery address.", "error")
                return redirect(url_for("checkout.checkout"))

            # Lock cart and product rows to protect inventory
            cursor.execute("""
                SELECT
                    ci.id AS cart_item_id,
                    ci.product_id,
                    ci.quantity,
                    p.name,
                    p.price,
                    p.stock_quantity,
                    p.status
                FROM cart_items ci
                JOIN products p ON ci.product_id = p.id
                WHERE ci.user_id = %s
                ORDER BY p.id
                FOR UPDATE
            """, (current_user.id,))

            items = cursor.fetchall()

            if not items:
                connection.rollback()
                flash("Your cart is empty.", "error")
                return redirect(url_for("cart.view_cart"))

            total = Decimal("0.00")

            for item in items:
                if item["status"] != "active":
                    connection.rollback()
                    flash(
                        f'{item["name"]} is no longer available.',
                        "error"
                    )
                    return redirect(url_for("cart.view_cart"))

                if item["quantity"] < 1:
                    connection.rollback()
                    flash("Invalid cart quantity.", "error")
                    return redirect(url_for("cart.view_cart"))

                if item["stock_quantity"] < item["quantity"]:
                    connection.rollback()
                    flash(
                        f'Insufficient stock for {item["name"]}.',
                        "error"
                    )
                    return redirect(url_for("cart.view_cart"))

                item["price"] = Decimal(str(item["price"]))
                item["subtotal"] = (
                    item["price"] * item["quantity"]
                ).quantize(Decimal("0.01"))

                total += item["subtotal"]

            total = total.quantize(Decimal("0.01"))

            # Ensure the amount fits DECIMAL(10,2)
            if total > Decimal("99999999.99"):
                connection.rollback()
                flash("Order amount exceeds the permitted limit.", "error")
                return redirect(url_for("cart.view_cart"))

            # Simulated online payments succeed for demonstration.
            # COD remains pending until collection.
            if payment_method == "COD":
                payment_status = "pending"
            else:
                payment_status = "success"

            order_status = "confirmed"
            transaction_reference = f"SIM-{uuid4().hex}"

            # Create the order
            cursor.execute("""
                INSERT INTO orders (
                    user_id,
                    address_id,
                    total_amount,
                    discount_amount,
                    final_amount,
                    currency,
                    order_status
                )
                VALUES (%s, %s, %s, %s, %s, 'INR', %s)
            """, (
                current_user.id,
                address_id,
                total,
                Decimal("0.00"),
                total,
                order_status
            ))

            order_id = cursor.lastrowid

            # Create order items and deduct stock
            for item in items:
                cursor.execute("""
                    INSERT INTO order_items (
                        order_id,
                        product_id,
                        product_name,
                        quantity,
                        unit_price,
                        subtotal
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    order_id,
                    item["product_id"],
                    item["name"],
                    item["quantity"],
                    item["price"],
                    item["subtotal"]
                ))

                cursor.execute("""
                    UPDATE products
                    SET stock_quantity = stock_quantity - %s
                    WHERE id = %s
                      AND status = 'active'
                      AND stock_quantity >= %s
                """, (
                    item["quantity"],
                    item["product_id"],
                    item["quantity"]
                ))

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        f'Inventory update failed for {item["name"]}.'
                    )

            # Create payment record
            cursor.execute("""
                INSERT INTO payments (
                    order_id,
                    payment_method,
                    payment_status,
                    amount,
                    transaction_reference
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (
                order_id,
                payment_method,
                payment_status,
                total,
                transaction_reference
            ))

            # Empty this customer's cart
            cursor.execute("""
                DELETE FROM cart_items
                WHERE user_id = %s
            """, (current_user.id,))

        # All database changes succeed together
        connection.commit()

        # Send order notification asynchronously through AWS Lambda.
        # Notification failure must not affect the completed order.
        notify_order_created(
            order_id=order_id,
            customer_id=current_user.id,
            amount=total,
            currency="INR"
        )

        return render_template(
            "order_success.html",
            order_id=order_id,
            total=total,
            payment_method=payment_method,
            payment_status=payment_status,
            transaction_reference=transaction_reference
        )

    except Exception:
        if connection:
            connection.rollback()

        flash(
            "Unable to place your order. No order changes were saved. "
            "Please try again.",
            "error"
        )
        return redirect(url_for("checkout.checkout"))

    finally:
        if connection:
            connection.close()


@checkout_bp.route("/address", methods=["GET", "POST"])
@login_required
def add_address():

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        address_line1 = request.form.get("address_line1", "").strip()
        address_line2 = request.form.get("address_line2", "").strip()
        city = request.form.get("city", "").strip()
        state = request.form.get("state", "").strip()
        postal_code = request.form.get("postal_code", "").strip()
        country = request.form.get("country", "India").strip()

        required_fields = [
            full_name, phone, address_line1,
            city, state, postal_code, country
        ]

        if not all(required_fields):
            flash("Please complete all required address fields.", "error")
            return redirect(url_for("checkout.add_address"))

        connection = None

        try:
            connection = get_db_connection()

            with connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO addresses (
                        user_id, full_name, phone,
                        address_line1, address_line2,
                        city, state, postal_code,
                        country, is_default
                    )
                    VALUES (%s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s)
                """, (
                    current_user.id,
                    full_name,
                    phone,
                    address_line1,
                    address_line2 or None,
                    city,
                    state,
                    postal_code,
                    country,
                    1
                ))

            connection.commit()
            flash("Delivery address saved successfully.", "success")
            return redirect(url_for("checkout.checkout"))

        except Exception:
            if connection:
                connection.rollback()

            flash("Unable to save delivery address.", "error")
            return redirect(url_for("checkout.add_address"))

        finally:
            if connection:
                connection.close()

    return render_template("address.html")
