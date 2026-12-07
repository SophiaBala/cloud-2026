import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

table = boto3.resource("dynamodb").Table(os.environ.get("RAW_TABLE", "iot-raw"))
TTL_SECONDS = 30 * 24 * 3600


def sort_key(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def save(messages):
    expires_at = int(time.time()) + TTL_SECONDS
    saved = 0
    with table.batch_writer(overwrite_by_pkeys=["sensor_id", "measured_at"]) as batch:
        for message_id, msg in messages:
            try:
                key = {"sensor_id": str(msg["sensor_id"]), "measured_at": sort_key(msg["measured_at"])}
            except (KeyError, TypeError, ValueError):
                continue
            batch.put_item(Item={
                **key,
                "message_id": message_id,
                "payload": json.loads(json.dumps(msg), parse_float=Decimal),
                "expires_at": expires_at,
            })
            saved += 1
    return saved


def plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def history(sensor_id, start, end, limit):
    response = table.query(
        KeyConditionExpression=Key("sensor_id").eq(sensor_id) & Key("measured_at").between(sort_key(start), sort_key(end)),
        ScanIndexForward=False,
        Limit=limit,
    )
    return [plain(item["payload"]) for item in response["Items"]]
