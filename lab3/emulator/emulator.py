import asyncio
import io
import json
import logging
import os
import random
import signal
from datetime import datetime, timezone

import aiohttp
from PIL import Image, ImageDraw

MODELS = {
    "temperature": {"unit": "C", "start": 21.0, "step": 0.2, "low": -40, "high": 85, "spike": 150.0},
    "humidity": {"unit": "%", "start": 45.0, "step": 0.5, "low": 0, "high": 100, "spike": 140.0},
    "illuminance": {"unit": "lx", "start": 300.0, "step": 15.0, "low": 0, "high": 100000, "spike": -50.0},
}

MAX_IMAGE_BYTES = 1024 * 1024
IMAGE_SIZE = (800, 600)

log = logging.getLogger("emulator")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def load_config():
    path = os.environ.get("CONFIG_FILE", os.path.join(os.path.dirname(__file__), "config.json"))
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    for key in ("target_url", "api_key", "duration_s", "log_every_s", "anomaly_rate"):
        cfg[key] = os.environ.get(key.upper(), cfg[key])
    default_uploads = cfg["target_url"].rsplit("/measurements", 1)[0] + "/uploads"
    cfg["uploads_url"] = os.environ.get("UPLOADS_URL", cfg.get("uploads_url") or default_uploads)
    for s in cfg["sensors"]:
        if s["sensor_type"] == "camera":
            s["interval_s"] = float(os.environ.get("CAMERA_INTERVAL_S", s["interval_s"]))
            if not 10 <= s["interval_s"] <= 30:
                raise SystemExit(f"{s['sensor_id']}: interval_s must be between 10 and 30")
            continue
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
            "measured_at": now_iso(),
        }


class Camera:
    def __init__(self, conf):
        self.id = conf["sensor_id"]
        self.type = "camera"
        self.interval = conf["interval_s"]
        self.location = conf["location"]
        self.sent = 0
        self.errors = 0
        self.uploaded_bytes = 0
        self.last_error = None
        self.frame = 0

    def snapshot(self, measured_at):
        self.frame += 1
        noise = Image.effect_noise(IMAGE_SIZE, 48)
        sky = Image.linear_gradient("L").resize(IMAGE_SIZE)
        image = Image.merge("RGB", (noise, sky, Image.effect_noise(IMAGE_SIZE, 24)))
        draw = ImageDraw.Draw(image)
        x = (self.frame * 37) % (IMAGE_SIZE[0] - 120)
        draw.rectangle((x, 380, x + 120, 480), fill=(240, 200, 40))
        draw.rectangle((0, 0, IMAGE_SIZE[0], 28), fill=(0, 0, 0))
        draw.text((8, 8), f"{self.id}  frame {self.frame}  {measured_at}", fill=(255, 255, 255))
        for quality in (85, 70, 50, 30):
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=quality)
            if buf.tell() <= MAX_IMAGE_BYTES:
                return buf.getvalue()
        raise RuntimeError("snapshot does not fit into 1 MB")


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


async def shoot(session, cfg, camera):
    headers = {"x-api-key": cfg["api_key"]}
    measured_at = now_iso()
    image = await asyncio.get_running_loop().run_in_executor(None, camera.snapshot, measured_at)
    try:
        ticket_req = {"sensor_id": camera.id, "content_type": "image/jpeg", "content_length": len(image)}
        async with session.post(cfg["uploads_url"], json=ticket_req, headers=headers) as resp:
            if resp.status != 201:
                raise RuntimeError(f"upload url: HTTP {resp.status}: {await resp.text()}")
            ticket = await resp.json()
        async with session.put(ticket["upload_url"], data=image, headers={"Content-Type": "image/jpeg"},
                               timeout=aiohttp.ClientTimeout(total=30)) as resp:
            if resp.status != 200:
                raise RuntimeError(f"upload: HTTP {resp.status}: {(await resp.text())[:300]}")
        camera.uploaded_bytes += len(image)
        msg = {
            "sensor_id": camera.id,
            "sensor_type": "camera",
            "value": len(image),
            "unit": "B",
            "location": camera.location,
            "measured_at": measured_at,
            "object_key": ticket["object_key"],
        }
        async with session.post(cfg["target_url"], json=msg, headers=headers) as resp:
            if not resp.ok:
                raise RuntimeError(f"measurement: HTTP {resp.status}: {await resp.text()}")
        camera.sent += 1
    except (aiohttp.ClientError, TimeoutError, RuntimeError, KeyError) as exc:
        camera.errors += 1
        camera.last_error = repr(exc)


async def run_camera(session, cfg, camera, stop):
    while not stop.is_set():
        await shoot(session, cfg, camera)
        try:
            await asyncio.wait_for(stop.wait(), camera.interval)
        except TimeoutError:
            pass


def log_totals(sensors, label="total"):
    for s in sensors:
        extra = f" uploaded_kb={s.uploaded_bytes // 1024}" if isinstance(s, Camera) else ""
        log.info("%s sent=%d errors=%d%s", s.id, s.sent, s.errors, extra)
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
    sensors = [Camera(s) if s["sensor_type"] == "camera" else Sensor(s) for s in cfg["sensors"]]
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
        await asyncio.gather(*(
            run_camera(session, cfg, s, stop) if isinstance(s, Camera) else run_sensor(session, cfg, s, stop)
            for s in sensors
        ))
    reporter.cancel()
    log_totals(sensors, "TOTAL")


if __name__ == "__main__":
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    asyncio.run(main())
