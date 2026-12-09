import json
import logging
import os

import boto3

logger = logging.getLogger(__name__)


def notify_order_created(order_id, customer_id, amount, currency="INR"):
    function_name = os.getenv("LAMBDA_FUNCTION_NAME")
    region = os.getenv("AWS_REGION", "us-east-1")

    if not function_name:
        logger.error("Lambda function name is not configured.")
        return False

    try:
        client = boto3.client("lambda", region_name=region)

        payload = {
            "order_id": order_id,
            "customer_id": customer_id,
            "amount": str(amount),
            "currency": currency
        }

        response = client.invoke(
            FunctionName=function_name,
            InvocationType="Event",
            Payload=json.dumps(payload).encode("utf-8")
        )

        if response.get("StatusCode") == 202:
            logger.info("Order notification queued for order %s", order_id)
            return True

        logger.error("Lambda invocation was not accepted: %s", response)
        return False

    except Exception:
        logger.exception("Could not queue Lambda notification for order %s", order_id)
        return False
