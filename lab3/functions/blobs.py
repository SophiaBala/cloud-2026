import os

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

BUCKET = os.environ.get("BLOB_BUCKET", "")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
UPLOAD_TTL = int(os.environ.get("UPLOAD_URL_TTL", "60"))
DOWNLOAD_TTL = int(os.environ.get("DOWNLOAD_URL_TTL", "300"))
MAX_IMAGE_BYTES = 1024 * 1024
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png"}

_client = None


def client():
    global _client
    if _client is None:
        _client = boto3.client(
            "s3",
            region_name=REGION,
            endpoint_url=f"https://s3.{REGION}.amazonaws.com",
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        )
    return _client


def key_prefix(sensor_id):
    return f"camera/{sensor_id}/"


def upload_url(key, content_type, content_length):
    return client().generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET, "Key": key, "ContentType": content_type, "ContentLength": content_length},
        ExpiresIn=UPLOAD_TTL,
    )


def download_url(key):
    return client().generate_presigned_url(
        "get_object",
        Params={"Bucket": BUCKET, "Key": key},
        ExpiresIn=DOWNLOAD_TTL,
    )


def head(key):
    try:
        meta = client().head_object(Bucket=BUCKET, Key=key)
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return None
        raise
    return {"size": meta["ContentLength"], "content_type": meta.get("ContentType")}


def with_image_url(row):
    key = row.get("object_key")
    if not key:
        row.pop("object_key", None)
        return row
    row["image_url"] = download_url(key)
    row["image_url_expires_in"] = DOWNLOAD_TTL
    return row
