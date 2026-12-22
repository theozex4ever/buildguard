"""A small in-memory BuildGuard API whose answers can be made to fail."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class StubServer:
    """`script` holds one behaviour per attempt POST; when empty, requests succeed.

    save-then-drop   commit, then close the connection without an answer
    drop             close the connection without committing
    save-then-500    commit, then answer 500
    other-edit       someone else changes the build first, so this one is stale
    """

    def __init__(self, artifact: dict | None):
        self.artifact = artifact
        self.revision = 0
        self.attempts: list[dict] = []
        self.posts = 0
        self.script: list[str] = []
        self.evidence_script: list[str] = []
        self.on_attempt = lambda: None
        self.down_after_post = False
        self.down = False
        self.registered: dict | None = None
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                stub.get(self)

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                stub.post(self, body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)

    def build(self) -> dict:
        items = [{"case_code": "TC-001", "attempts": self.attempts}]
        return {
            "id": 7,
            "build_number": 1047,
            "revision": self.revision,
            "readiness": "Pending",
            "artifact": self.artifact,
            "items": items,
        }

    @staticmethod
    def answer(handler, status, payload):
        data = json.dumps(payload).encode()
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def refuse(self, handler, status, code):
        self.answer(handler, status, {"error": {"code": code, "message": f"Refused: {code}"}})

    def get(self, handler):
        if self.down:
            return  # closes the connection unanswered
        if handler.path != "/api/builds/7":
            return self.refuse(handler, 404, "build-not-found")
        self.answer(handler, 200, self.build())

    def post(self, handler, body):
        if handler.path == "/api/builds":
            self.registered = json.loads(body)
            return self.answer(handler, 201, {"id": 7, "revision": 0, "readiness": "Pending"})
        if handler.path.endswith("/evidence"):
            return self.save_evidence(handler, body)
        self.record(handler, json.loads(body))

    def record(self, handler, data):
        self.posts += 1
        self.on_attempt()
        self.down = self.down_after_post
        behaviour = self.script.pop(0) if self.script else "ok"
        if behaviour == "drop":
            return
        if behaviour == "other-edit":
            self.revision += 1
        if data["revision"] != self.revision:
            return self.refuse(handler, 409, "stale-revision")
        self.revision += 1
        attempt = {"sequence": len(self.attempts) + 1, "evidence": [], **data}
        attempt["recorded_notes"] = data["notes"]
        self.attempts.append(attempt)
        if behaviour == "save-then-drop":
            return
        if behaviour == "save-then-500":
            return self.refuse(handler, 500, "internal")
        self.answer(handler, 201, {"attempt": attempt, "revision": self.revision})

    def save_evidence(self, handler, body):
        behaviour = self.evidence_script.pop(0) if self.evidence_script else "ok"
        if behaviour == "refuse":
            return self.refuse(handler, 422, "invalid-fields")
        head, _, rest = body.partition(b"\r\n\r\n")
        name = head.split(b'filename="')[1].split(b'"')[0].decode()
        content = rest.rsplit(b"\r\n--", 1)[0].decode()
        sequence = int(handler.path.split("/")[-2])
        self.attempts[sequence - 1]["evidence"].append({"filename": name, "content": content})
        if behaviour == "save-then-drop":
            return
        self.answer(handler, 201, {"id": 1})
