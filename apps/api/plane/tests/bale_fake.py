"""In-memory fake of the exercised Bale endpoints. Never uses real credentials."""
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition
import json


@dataclass
class FakeBale:
    pending: list = field(default_factory=list)
    sent: list = field(default_factory=list)
    offsets: list = field(default_factory=list)
    responses: list = field(default_factory=list)
    webhook: str = ""
    update_ready: Condition = field(default_factory=Condition, repr=False)

    def handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if size > 100_000:
                        self.respond(413, {"ok": False, "error_code": 413})
                        return
                    data = json.loads(self.rfile.read(size) or b"{}")
                except (ValueError, OverflowError):
                    self.respond(400, {"ok": False, "error_code": 400})
                    return
                method = self.path.removeprefix("/botfake:test/")
                if self.path == "/fixture":
                    if isinstance(data.get("update"), dict):
                        with fake.update_ready:
                            fake.pending.append(data["update"])
                            fake.update_ready.notify_all()
                    result = {"sent": fake.sent, "offsets": fake.offsets}
                elif method == "getMe":
                    result = {"id": 42, "username": "synthetic_crm_bot", "is_bot": True}
                elif method == "getWebhookInfo":
                    result = {"url": fake.webhook}
                elif method == "getUpdates":
                    offset = data.get("offset", 0)
                    with fake.update_ready:
                        fake.offsets.append(offset)
                        fake.pending[:] = [row for row in fake.pending if row["update_id"] >= offset]
                        wait = max(0, min(int(data.get("timeout", 0)), 30))
                        fake.update_ready.wait_for(lambda: bool(fake.pending), timeout=wait)
                        result = fake.pending[:data.get("limit", 50)]
                elif method == "sendMessage":
                    if fake.responses:
                        code, wait = fake.responses.pop(0)
                        self.respond(code, {"ok": False, "error_code": code, "parameters": {"retry_after": wait}})
                        return
                    fake.sent.append(data)
                    result = {"message_id": len(fake.sent)}
                elif method == "answerCallbackQuery":
                    result = True
                else:
                    self.respond(404, {"ok": False, "error_code": 404})
                    return
                self.respond(200, {"ok": True, "result": result})

            def respond(self, status, payload):
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return Handler


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), FakeBale().handler()).serve_forever()
