"""Local stand-ins for Gemini and Supabase Storage (the sandbox/CI can't reach the real services).
They speak the same HTTP protocol the app uses, validate the headers/paths the app is supposed to send,
record every request, and can inject failures, so the real client code paths are exercised end to end."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Server:
    def __init__(self, handler_cls, port: int = 0):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
        self.httpd.owner = self
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.lock = threading.Lock()
        self.requests: list[dict] = []

    def record(self, **kw):
        with self.lock:
            self.requests.append(kw)


# ------------------------------------------------------------------ Gemini
class _GeminiHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # keep test output quiet
        pass

    def do_POST(self):
        owner: FakeGemini = self.server.owner
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        m = re.match(r"^/v1beta/models/([^:]+):generateContent$", self.path)
        gc = body.get("generationConfig", {})
        style = "response_format" if "responseFormat" in gc else "mime_type" if "responseMimeType" in gc else "plain"
        owner.record(path=self.path, model=m.group(1) if m else None, style=style, headers={k.lower(): v for k, v in self.headers.items()}, body=body)
        if not m:
            return self._send(404, {"error": {"message": "not found"}})
        status, headers, payload = owner.respond(m.group(1), style, body)
        if status == "hang":
            threading.Event().wait(5)
            return
        self._send(status, payload, headers)

    def _send(self, status, payload, headers=None):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def _candidate_text(text: str) -> dict:
    return json.loads(text.split("DATA:\n", 1)[1] if "DATA:\n" in text else text)


class FakeGemini(_Server):
    """`script` is a list of callables(model, style, body)->(status, headers, json) used one per call; when empty a
    well-behaved model answers. Helper builders below cover the failure modes we care about."""

    def __init__(self, port: int = 0):
        super().__init__(_GeminiHandler, port)
        self.script: list = []
        self.reject_styles: set[str] = set()
        self.unknown_models: set[str] = set()

    def reset(self):
        with self.lock:
            self.requests.clear()
        self.script.clear()
        self.reject_styles.clear()
        self.unknown_models.clear()

    # default behaviour: an honest model
    def respond(self, model, style, body):
        if self.script:
            return self.script.pop(0)(model, style, body)
        if model in self.unknown_models:
            return 404, {}, {"error": {"code": 404, "message": f"models/{model} is not found"}}
        if style in self.reject_styles:
            return 400, {}, {"error": {"code": 400, "message": f'Invalid JSON payload received. Unknown name "{style}"'}}
        return 200, {}, self.ok_response(body)

    @staticmethod
    def ok_response(body, **override):
        text = body["contents"][0]["parts"][0]["text"]
        data = _candidate_text(text)
        cands = data.get("candidates", [])
        top = (data.get("top_items") or [{}])[0]
        out = {
            "summary": f"You placed {data['orders']} orders so far and {top.get('name', 'your favourites')} is a clear favourite.",
            "patterns": [f"Your average order is {data['average_order_value']}."],
            "recommendations": [{"item_id": c["id"], "reason": f"Matches what you like at {c['restaurant']}."} for c in cands[:2]],
        }
        out.update(override)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(out)}]}, "finishReason": "STOP"}]}

    @staticmethod
    def text_response(text, finish="STOP"):
        return lambda m, s, b: (200, {}, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}]})

    @staticmethod
    def status_response(status, message="error", headers=None):
        return lambda m, s, b: (status, headers or {}, {"error": {"code": status, "message": message}})

    @staticmethod
    def override(**override):
        return lambda m, s, b: (200, {}, FakeGemini.ok_response(b, **override))


# ------------------------------------------------------------------ Supabase Storage
class _SupabaseHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _auth_ok(self) -> bool:
        return self.headers.get("apikey") == self.server.owner.key

    def _send(self, status, payload=b"", ctype="application/json"):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle(self, method):
        owner: FakeSupabase = self.server.owner
        length = int(self.headers.get("content-length", 0))
        body = self.rfile.read(length) if length else b""
        owner.record(method=method, path=self.path, headers={k.lower(): v for k, v in self.headers.items()}, size=len(body))
        pub = re.match(r"^/storage/v1/object/public/([^/]+)/(.+)$", self.path)
        if method == "GET" and pub:  # public bucket: no auth needed
            obj = owner.objects.get((pub.group(1), pub.group(2)))
            return self._send(200, obj[0], obj[1]) if obj else self._send(404, {"error": "not_found", "message": "Object not found"})
        if not self._auth_ok():
            return self._send(401, {"error": "Unauthorized", "message": "Invalid API key"})
        status = owner.next_failure()
        if status is not None:
            if status == "hang":
                threading.Event().wait(5)
                return
            return self._send(status, {"error": "boom", "message": "injected failure"})
        if method == "POST" and self.path == "/storage/v1/bucket":
            if owner.bucket_exists:
                return self._send(409, {"error": "Duplicate", "message": "The resource already exists", "statusCode": "409"})
            owner.bucket_exists = True
            return self._send(200, {"name": json.loads(body)["name"]})
        obj = re.match(r"^/storage/v1/object/([^/]+)/(.+)$", self.path)
        if obj and method == "POST":
            if (obj.group(1), obj.group(2)) in owner.objects and self.headers.get("x-upsert") != "true":
                return self._send(409, {"error": "Duplicate", "message": "The resource already exists"})
            owner.objects[(obj.group(1), obj.group(2))] = (body, self.headers.get("content-type", "application/octet-stream"))
            return self._send(200, {"Id": "x", "Key": f"{obj.group(1)}/{obj.group(2)}"})
        if obj and method == "DELETE":
            existed = owner.objects.pop((obj.group(1), obj.group(2)), None) is not None
            return self._send(200 if existed else 404, {"message": "Successfully deleted" if existed else "not found"})
        self._send(404, {"error": "not_found"})

    def do_POST(self): self._handle("POST")
    def do_GET(self): self._handle("GET")
    def do_DELETE(self): self._handle("DELETE")


class FakeSupabase(_Server):
    def __init__(self, key: str, port: int = 0):
        super().__init__(_SupabaseHandler, port)
        self.key = key
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.bucket_exists = False
        self.fail_next: list = []

    def next_failure(self):
        """HTTP status to fail the next (authenticated) request with, or None. Overridable."""
        return self.fail_next.pop(0) if self.fail_next else None

    def reset(self):
        with self.lock:
            self.requests.clear()
        self.objects.clear()
        self.fail_next.clear()
        self.bucket_exists = False
