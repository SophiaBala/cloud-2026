import json
from datetime import datetime, timedelta, timezone

import blobs
import db
import raw_store

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
DEFAULT_WINDOW = timedelta(hours=24)


def reply(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def parse_time(name, raw, default):
    if raw is None:
        return default
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"{name} must be ISO 8601, for example 2026-12-01T20:00:00Z")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_limit(raw):
    if raw is None:
        return DEFAULT_LIMIT
    if not raw.isdigit() or not 1 <= int(raw) <= MAX_LIMIT:
        raise ValueError(f"limit must be an integer from 1 to {MAX_LIMIT}")
    return int(raw)


def iso(value):
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def handler(event, context):
    sensor_id = event["pathParameters"]["sensor_id"]
    query = event.get("queryStringParameters") or {}
    try:
        end = parse_time("to", query.get("to"), datetime.now(timezone.utc))
        start = parse_time("from", query.get("from"), end - DEFAULT_WINDOW)
        limit = parse_limit(query.get("limit"))
        source = query.get("source", "sql")
        if source not in ("sql", "dynamodb"):
            raise ValueError("source must be sql or dynamodb")
        if start > end:
            raise ValueError("from must be earlier than to")
    except ValueError as exc:
        return reply(400, {"message": str(exc)})

    if source == "dynamodb":
        rows = raw_store.history(sensor_id, start, end, limit)
    else:
        db.ensure_schema()
        rows = db.history(sensor_id, iso(start), iso(end), limit)
    return reply(200, [blobs.with_image_url(row) for row in rows])
