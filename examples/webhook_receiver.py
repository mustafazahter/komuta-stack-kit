"""Receiver for stack_kit outgoing webhooks (WEBHOOKS_OUT) using only the standard library.

    RECEIVER_SECRET=whsec-change-me python examples/webhook_receiver.py   # listens on :9000

Point a stack at it:  WEBHOOKS_OUT=http://127.0.0.1:9000/events|whsec-change-me
"""

import hashlib
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SECRET = os.environ.get("RECEIVER_SECRET", "")
TOLERANCE = 300  # seconds


def verify(secret: str, body: bytes, timestamp: str, signature: str) -> bool:
    """Same algorithm as stack_kit.verify_signature (copy this into any receiver)."""
    try:
        if abs(time.time() - int(timestamp)) > TOLERANCE:
            return False
    except (TypeError, ValueError):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        ok = verify(SECRET, body, self.headers.get("X-Stack-Timestamp", ""), self.headers.get("X-Stack-Signature", ""))
        if not ok:
            self.send_response(401)
            self.end_headers()
            return
        event = json.loads(body)
        print(f"verified {self.headers['X-Stack-Event']} #{event['id']}: {event['data']}", flush=True)
        self.send_response(204)
        self.end_headers()


if __name__ == "__main__":
    if not SECRET:
        raise SystemExit("set RECEIVER_SECRET")
    HTTPServer(("127.0.0.1", int(os.environ.get("RECEIVER_PORT", "9000"))), Handler).serve_forever()
