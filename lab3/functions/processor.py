import json
import logging

import db
import raw_store
from sensors import InvalidMeasurement, process

log = logging.getLogger()
log.setLevel(logging.INFO)


def parse(records, failures):
    parsed = []
    for record in records:
        try:
            parsed.append((record["messageId"], json.loads(record["body"])))
        except ValueError:
            log.warning("message %s is not JSON", record["messageId"])
            failures.append(record["messageId"])
    return sorted(parsed, key=lambda item: (str(item[1].get("sensor_id")), str(item[1].get("measured_at"))))


def handler(event, context):
    db.ensure_schema()
    failures, rows, previous = [], [], {}
    messages = parse(event["Records"], failures)
    raw_saved = raw_store.save(messages)

    for message_id, msg in messages:
        try:
            sensor_id = msg["sensor_id"]
            if sensor_id not in previous:
                previous[sensor_id] = db.previous_value(sensor_id, msg["measured_at"])
            row = {
                "object_key": None,
                **process(msg, previous[sensor_id]),
                "sensor_id": sensor_id,
                "sensor_type": msg["sensor_type"],
                "measured_at": msg["measured_at"],
                "raw_value": msg["value"],
                "raw_unit": msg["unit"],
                "lat": msg["location"]["lat"],
                "lon": msg["location"]["lon"],
                "message_id": message_id,
            }
        except (InvalidMeasurement, KeyError, TypeError, ValueError) as exc:
            log.warning("message %s rejected: %s", message_id, exc)
            failures.append(message_id)
            continue
        if row["status"] != "out_of_range":
            previous[sensor_id] = row["value"]
        rows.append(row)

    inserted = db.insert_measurements(rows)
    log.info(json.dumps({
        "received": len(event["Records"]),
        "raw_saved": raw_saved,
        "inserted": inserted,
        "duplicates": len(rows) - inserted,
        "failed": len(failures),
        "anomalies": sum(r["status"] != "ok" for r in rows),
    }))
    return {"batchItemFailures": [{"itemIdentifier": m} for m in failures]}
