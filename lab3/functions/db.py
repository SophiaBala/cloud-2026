import json
import os
import time

import boto3
from botocore.exceptions import ClientError

rds = boto3.client("rds-data")
TARGET = {
    "resourceArn": os.environ.get("DB_CLUSTER_ARN", ""),
    "secretArn": os.environ.get("DB_SECRET_ARN", ""),
    "database": os.environ.get("DB_NAME", "iot"),
}
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.sql")
schema_ready = False


def execute(sql, params=None, **extra):
    for _ in range(15):
        try:
            return rds.execute_statement(sql=sql, parameters=params or [], **TARGET, **extra)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "DatabaseResumingException":
                raise
            time.sleep(3)
    raise RuntimeError("database is still resuming")


def ensure_schema():
    global schema_ready
    if schema_ready:
        return
    with open(SCHEMA_FILE, encoding="utf-8") as f:
        for statement in f.read().split(";"):
            if not statement.strip():
                continue
            try:
                execute(statement)
            except ClientError as exc:
                if "already exists" not in str(exc) and "duplicate key" not in str(exc):
                    raise
    schema_ready = True


def text(name, value):
    return {"name": name, "value": {"isNull": True} if value is None else {"stringValue": str(value)}}


def number(name, value):
    return {"name": name, "value": {"isNull": True} if value is None else {"doubleValue": float(value)}}


def timestamp(name, iso):
    return {"name": name, "typeHint": "TIMESTAMP", "value": {"stringValue": iso.replace("T", " ").rstrip("Z")}}


def previous_value(sensor_id, before):
    result = execute(
        "SELECT value FROM measurements WHERE sensor_id = :sensor_id AND measured_at < :before "
        "AND measured_at >= :before - interval '5 minutes' AND status <> 'out_of_range' "
        "ORDER BY measured_at DESC LIMIT 1",
        [text("sensor_id", sensor_id), timestamp("before", before)],
    )
    records = result.get("records") or []
    return records[0][0]["doubleValue"] if records else None


COLUMNS = ("sensor_id", "measured_at", "sensor_type", "value", "unit", "raw_value", "raw_unit",
           "delta", "status", "lat", "lon", "message_id", "object_key")


def insert_measurements(rows):
    if not rows:
        return 0
    values, params = [], []
    for i, row in enumerate(rows):
        values.append("(" + ", ".join(f":{c}{i}" for c in COLUMNS) + ")")
        params += [
            text(f"sensor_id{i}", row["sensor_id"]),
            timestamp(f"measured_at{i}", row["measured_at"]),
            text(f"sensor_type{i}", row["sensor_type"]),
            number(f"value{i}", row["value"]),
            text(f"unit{i}", row["unit"]),
            number(f"raw_value{i}", row["raw_value"]),
            text(f"raw_unit{i}", row["raw_unit"]),
            number(f"delta{i}", row["delta"]),
            text(f"status{i}", row["status"]),
            number(f"lat{i}", row["lat"]),
            number(f"lon{i}", row["lon"]),
            text(f"message_id{i}", row["message_id"]),
            text(f"object_key{i}", row.get("object_key")),
        ]
    sql = (f"INSERT INTO measurements ({', '.join(COLUMNS)}) VALUES {', '.join(values)} "
           "ON CONFLICT (sensor_id, measured_at) DO NOTHING RETURNING sensor_id")
    return len(execute(sql, params).get("records") or [])


def history(sensor_id, start, end, limit):
    result = execute(
        "SELECT sensor_id, sensor_type, value, unit, raw_value, raw_unit, delta, status, object_key, "
        "json_build_object('lat', lat, 'lon', lon) AS location, "
        "to_char(measured_at AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"') AS measured_at "
        "FROM measurements WHERE sensor_id = :sensor_id AND measured_at >= :since AND measured_at <= :until "
        "ORDER BY measured_at DESC LIMIT :limit",
        [
            text("sensor_id", sensor_id),
            timestamp("since", start),
            timestamp("until", end),
            {"name": "limit", "value": {"longValue": limit}},
        ],
        formatRecordsAs="JSON",
    )
    rows = json.loads(result.get("formattedRecords") or "[]")
    for row in rows:
        if isinstance(row["location"], str):
            row["location"] = json.loads(row["location"])
    return rows
