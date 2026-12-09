import json
import re
import uuid
from datetime import datetime, timezone

import blobs

SENSOR_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def reply(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def validate(body):
    sensor_id = body.get("sensor_id")
    content_type = body.get("content_type")
    size = body.get("content_length")
    if not isinstance(sensor_id, str) or not SENSOR_ID.match(sensor_id):
        raise ValueError("sensor_id must be 1-64 letters, digits, '-' or '_'")
    if content_type not in blobs.IMAGE_TYPES:
        raise ValueError(f"content_type must be one of {sorted(blobs.IMAGE_TYPES)}")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= blobs.MAX_IMAGE_BYTES:
        raise ValueError(f"content_length must be an integer from 1 to {blobs.MAX_IMAGE_BYTES}")
    return sensor_id, content_type, size


def handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
        if not isinstance(body, dict):
            raise ValueError("body must be a JSON object")
        sensor_id, content_type, size = validate(body)
    except ValueError as exc:
        return reply(400, {"message": str(exc)})

    now = datetime.now(timezone.utc)
    key = f"{blobs.key_prefix(sensor_id)}{now:%Y/%m/%d}/{now:%H%M%S}-{uuid.uuid4().hex}.{blobs.IMAGE_TYPES[content_type]}"
    return reply(201, {
        "object_key": key,
        "upload_url": blobs.upload_url(key, content_type, size),
        "method": "PUT",
        "headers": {"Content-Type": content_type, "Content-Length": str(size)},
        "expires_in": blobs.UPLOAD_TTL,
    })
