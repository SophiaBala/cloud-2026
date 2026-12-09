import blobs


class InvalidMeasurement(Exception):
    pass


def convert(msg, units):
    if msg["unit"] not in units:
        raise InvalidMeasurement(f"unsupported unit {msg['unit']!r} for {msg['sensor_type']}")
    return round(units[msg["unit"]](float(msg["value"])), 3)


def classify(value, low, high, delta, max_jump):
    if not low <= value <= high:
        return "out_of_range"
    if delta is not None and abs(delta) > max_jump:
        return "anomaly"
    return "ok"


def result(msg, value, unit, previous, low, high, max_jump):
    delta = None if previous is None else round(value - previous, 3)
    return {
        "value": value,
        "unit": unit,
        "delta": delta,
        "status": classify(value, low, high, delta, max_jump),
    }


def process_temperature(msg, previous):
    value = convert(msg, {"C": lambda v: v, "F": lambda v: (v - 32) * 5 / 9, "K": lambda v: v - 273.15})
    return result(msg, value, "C", previous, low=-40, high=85, max_jump=5)


def process_humidity(msg, previous):
    value = convert(msg, {"%": lambda v: v})
    return result(msg, value, "%", previous, low=0, high=100, max_jump=10)


def process_illuminance(msg, previous):
    value = convert(msg, {"lx": lambda v: v, "klx": lambda v: v * 1000})
    return result(msg, value, "lx", previous, low=0, high=100000, max_jump=2000)


def process_camera(msg, previous):
    size = convert(msg, {"B": lambda v: v, "kB": lambda v: v * 1024})
    key = msg.get("object_key")
    if not isinstance(key, str) or not key.startswith(blobs.key_prefix(msg["sensor_id"])):
        raise InvalidMeasurement(f"object_key {key!r} does not belong to {msg['sensor_id']}")
    stored = blobs.head(key)
    if stored is None:
        raise InvalidMeasurement(f"object {key} is not in the bucket")
    if stored["size"] > blobs.MAX_IMAGE_BYTES or stored["content_type"] not in blobs.IMAGE_TYPES:
        status = "out_of_range"
    elif stored["size"] != size:
        status = "anomaly"
    else:
        status = "ok"
    return {
        "value": round(stored["size"] / 1024, 3),
        "unit": "kB",
        "delta": None,
        "status": status,
        "object_key": key,
    }


HANDLERS = {
    "temperature": process_temperature,
    "humidity": process_humidity,
    "illuminance": process_illuminance,
    "camera": process_camera,
}


def process(msg, previous):
    handler = HANDLERS.get(msg.get("sensor_type"))
    if handler is None:
        raise InvalidMeasurement(f"unknown sensor_type {msg.get('sensor_type')!r}")
    return handler(msg, previous)
