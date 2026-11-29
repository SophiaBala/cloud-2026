import asyncio
import json
import logging
import os
import random
import signal
from datetime import datetime, timezone

import aiohttp

MODELS = {
    "temperature": {"unit": "C", "start": 21.0, "step": 0.2, "low": -40, "high": 85, "spike": 150.0},
    "humidity": {"unit": "%", "start": 45.0, "step": 0.5, "low": 0, "high": 100, "spike": 140.0},
    "illuminance": {"unit": "lx", "start": 300.0, "step": 15.0, "low": 0, "high": 100000, "spike": -50.0},
}

log = logging.getLogger("emulator")


def load_config():
    path = os.environ.get("CONFIG_FILE", os.path.join(os.path.dirname(__file__), "config.json"))
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    for key in ("target_url", "api_key", "duration_s", "log_every_s", "anomaly_rate"):
        cfg[key] = os.environ.get(key.upper(), cfg[key])
    for s in cfg["sensors"]:
        s["interval_ms"] = int(os.environ.get(f"{s['sensor_type'].upper()}_INTERVAL_MS", s["interval_ms"]))
        if not 20 <= s["interval_ms"] <= 100:
            raise SystemExit(f"{s['sensor_id']}: interval_ms must be between 20 and 100")
    return cfg


class Sensor:
    def __init__(self, conf):
        self.id = conf["sensor_id"]
        self.type = conf["sensor_type"]
        self.interval = conf["interval_ms"] / 1000
        self.location = conf["location"]
        self.model = MODELS[self.type]
        self.value = self.model["start"]
        self.sent = 0
        self.errors = 0
        self.last_error = None

    def message(self, anomaly_rate):
        m = self.model
        if random.random() < anomaly_rate:
            value = m["spike"]
        else:
            self.value = min(m["high"], max(m["low"], self.value + random.gauss(0, m["step"])))
            value = round(self.value, 2)
        return {
            "sensor_id": self.id,
            "sensor_type": self.type,
            "value": value,
            "unit": m["unit"],
            "location": self.location,
            "measured_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        }


async def send(session, cfg, sensor, msg):
    try:
        async with session.post(cfg["target_url"], json=msg, headers={"x-api-key": cfg["api_key"]}) as resp:
            if resp.ok:
                sensor.sent += 1
                return
            error = f"HTTP {resp.status}: {await resp.text()}"
    except (aiohttp.ClientError, TimeoutError) as exc:
        error = repr(exc)
    sensor.errors += 1
    sensor.last_error = error


async def run_sensor(session, cfg, sensor, stop):
    tasks = set()
    while not stop.is_set():
        task = asyncio.create_task(send(session, cfg, sensor, sensor.message(float(cfg["anomaly_rate"]))))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        await asyncio.sleep(sensor.interval)
    await asyncio.gather(*tasks)


def log_totals(sensors, label="total"):
    for s in sensors:
        log.info("%s sent=%d errors=%d", s.id, s.sent, s.errors)
        if s.last_error:
            log.warning("%s last error: %s", s.id, s.last_error)
            s.last_error = None
    log.info("%s sent=%d errors=%d", label, sum(s.sent for s in sensors), sum(s.errors for s in sensors))


async def report(sensors, every):
    while True:
        await asyncio.sleep(every)
        log_totals(sensors)


async def main():
    cfg = load_config()
    sensors = [Sensor(s) for s in cfg["sensors"]]
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGINT, stop.set)
    loop.add_signal_handler(signal.SIGTERM, stop.set)
    if float(cfg["duration_s"]) > 0:
        loop.call_later(float(cfg["duration_s"]), stop.set)

    log.info("sending to %s for %s s", cfg["target_url"], cfg["duration_s"])
    reporter = asyncio.create_task(report(sensors, float(cfg["log_every_s"])))
    timeout = aiohttp.ClientTimeout(total=5)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        await asyncio.gather(*(run_sensor(session, cfg, s, stop) for s in sensors))
    reporter.cancel()
    log_totals(sensors, "TOTAL")


if __name__ == "__main__":
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())
