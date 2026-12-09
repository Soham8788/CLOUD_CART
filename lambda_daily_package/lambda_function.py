import json
import os
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pymysql
import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

sns = boto3.client("sns", region_name="us-east-1")


def lambda_handler(event, context):
    connection = None

    try:
        connection = pymysql.connect(
            host=os.environ["DB_HOST"],
            port=int(os.getenv("DB_PORT", "3306")),
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            database=os.environ["DB_NAME"],
            connect_timeout=10,
            read_timeout=20,
            cursorclass=pymysql.cursors.DictCursor
        )

        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total_orders,
                    COALESCE(SUM(final_amount), 0) AS total_revenue
                FROM orders
                WHERE DATE(created_at) = %s
                  AND order_status != 'cancelled'
            """, (today,))
            order_stats = cursor.fetchone()

            cursor.execute("""
                SELECT
                    payment_status,
                    COUNT(*) AS payment_count,
                    COALESCE(SUM(amount), 0) AS payment_amount
                FROM payments p
                JOIN orders o ON o.id = p.order_id
                WHERE DATE(o.created_at) = %s
                GROUP BY payment_status
            """, (today,))
            payment_stats = cursor.fetchall()

        payment_lines = [
            f"{row['payment_status']}: {row['payment_count']} "
            f"payments, INR {row['payment_amount']}"
            for row in payment_stats
        ]

        report = (
            f"CloudCart Daily Order Summary\n"
            f"Date: {today}\n\n"
            f"Total Orders: {order_stats['total_orders']}\n"
            f"Total Revenue: INR {order_stats['total_revenue']}\n\n"
            f"Payment Summary:\n"
            + ("\n".join(payment_lines) if payment_lines else "No payments")
        )

        response = sns.publish(
            TopicArn=os.environ["SNS_TOPIC_ARN"],
            Subject=f"CloudCart Daily Summary - {today}",
            Message=report
        )

        logger.info(
            "Daily summary published successfully. SNS MessageId: %s",
            response["MessageId"]
        )

        return {
            "statusCode": 200,
            "body": json.dumps({
                "status": "success",
                "date": str(today),
                "total_orders": order_stats["total_orders"]
            })
        }

    except Exception:
        logger.exception("Daily order summary failed")
        raise

    finally:
        if connection:
            connection.close()
