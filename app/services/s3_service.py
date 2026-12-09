import os
import uuid
import boto3

from werkzeug.utils import secure_filename
from botocore.exceptions import ClientError

AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET = os.getenv("S3_BUCKET")

s3_client = boto3.client(
    "s3",
    region_name=AWS_REGION
)

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def upload_product_image(file):
    if not file or not file.filename:
        raise ValueError("No image selected.")

    filename = secure_filename(file.filename)
    extension = filename.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Only JPG, PNG and WEBP images are allowed.")

    image_key = f"products/{uuid.uuid4().hex}.{extension}"

    s3_client.upload_fileobj(
        file,
        S3_BUCKET,
        image_key,
        ExtraArgs={
            "ContentType": file.mimetype or "application/octet-stream"
        }
    )

    return image_key


def get_image_url(image_key, expiration=3600):
    if not image_key:
        return None

    return s3_client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": S3_BUCKET,
            "Key": image_key
        },
        ExpiresIn=expiration
    )


def delete_product_image(image_key):
    if not image_key:
        return

    s3_client.delete_object(
        Bucket=S3_BUCKET,
        Key=image_key
    )
