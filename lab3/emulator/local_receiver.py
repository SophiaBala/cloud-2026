import json
import os
import uuid
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jsonschema import Draft4Validator

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "..", "schema", "measurement.json")
API_KEY = os.environ.get("API_KEY", "local-dev-key")

with open(SCHEMA_FILE, encoding="utf-8") as f:
    validator = Draft4Validator(json.load(f))

stats = Counter()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body):
        stats["accepted" if status == 202 else "rejected"] += 1
        if sum(stats.values()) % 500 == 0:
            print(dict(stats), flush=True)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.headers.get("x-api-key") != API_KEY:
            return self.reply(403, {"message": "Forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        except ValueError:
            return self.reply(400, {"message": "body is not valid JSON"})
        errors = [f"{'/'.join(map(str, e.path)) or 'body'}: {e.message}" for e in validator.iter_errors(body)]
        if errors:
            return self.reply(400, {"message": "Invalid request body", "details": errors})
        self.reply(202, {"message_id": str(uuid.uuid4())})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print("listening on http://localhost:8080/measurements", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
