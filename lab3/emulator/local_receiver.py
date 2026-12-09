import json
import os
import uuid
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jsonschema import Draft4Validator

SCHEMA_DIR = os.path.join(os.path.dirname(__file__), "..", "schema")
API_KEY = os.environ.get("API_KEY", "local-dev-key")


def load(name):
    with open(os.path.join(SCHEMA_DIR, name), encoding="utf-8") as f:
        return Draft4Validator(json.load(f))


measurement = load("measurement.json")
upload = load("upload.json")
bucket = {}
tickets = {}
stats = Counter()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, kind="measurement"):
        stats[f"{kind}_{'ok' if status < 300 else 'rejected'}"] += 1
        if sum(stats.values()) % 500 == 0 or kind != "measurement":
            print(dict(stats), flush=True)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def check(self, validator, kind):
        if self.headers.get("x-api-key") != API_KEY:
            self.reply(403, {"message": "Forbidden"}, kind)
            return None
        try:
            body = json.loads(self.body())
        except ValueError:
            self.reply(400, {"message": "body is not valid JSON"}, kind)
            return None
        errors = [f"{'/'.join(map(str, e.path)) or 'body'}: {e.message}" for e in validator.iter_errors(body)]
        if errors:
            self.reply(400, {"message": "Invalid request body", "details": errors}, kind)
            return None
        return body

    def do_POST(self):
        if self.path == "/uploads":
            return self.new_upload()
        body = self.check(measurement, "measurement")
        if body is None:
            return
        if body["sensor_type"] == "camera" and body["object_key"] not in bucket:
            return self.reply(400, {"message": f"object {body['object_key']} was never uploaded"}, "camera")
        kind = "camera" if body["sensor_type"] == "camera" else "measurement"
        self.reply(202, {"message_id": str(uuid.uuid4())}, kind)

    def new_upload(self):
        body = self.check(upload, "ticket")
        if body is None:
            return
        key = f"camera/{body['sensor_id']}/{uuid.uuid4().hex}.jpg"
        tickets[key] = (body["content_type"], body["content_length"])
        self.reply(201, {
            "object_key": key,
            "upload_url": f"http://{self.headers['Host']}/bucket/{key}",
            "method": "PUT",
            "headers": {"Content-Type": body["content_type"], "Content-Length": str(body["content_length"])},
            "expires_in": 60,
        }, "ticket")

    def do_PUT(self):
        key = self.path.removeprefix("/bucket/")
        ticket = tickets.pop(key, None)
        data = self.body()
        if ticket is None or (self.headers.get("Content-Type"), len(data)) != ticket:
            return self.reply(403, {"message": "SignatureDoesNotMatch"}, "upload")
        bucket[key] = data
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()
        stats["upload_ok"] += 1

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("listening on http://localhost:8080/measurements and /uploads", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
