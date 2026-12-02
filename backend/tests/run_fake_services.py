"""Runs the fake Gemini + fake Supabase Storage as stand-alone servers for the browser rehearsal
(e2e/run-part3.sh). Behaviour is steered from the test through small files in $FAKE_DIR:

  gemini_mode     ok | 500 | 429 | garbage
  supabase_fail   a number: fail that many upcoming storage requests with HTTP 500
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.fakes import FakeGemini, FakeSupabase  # noqa: E402

FAKE_DIR = os.environ.get("FAKE_DIR", "/tmp/campusbite-fakes")
os.makedirs(FAKE_DIR, exist_ok=True)


def read(name, default=""):
    try:
        return open(os.path.join(FAKE_DIR, name)).read().strip() or default
    except OSError:
        return default


class SteerableGemini(FakeGemini):
    def respond(self, model, style, body):
        mode = read("gemini_mode", "ok")
        if mode == "500":
            return 500, {}, {"error": {"code": 500, "message": "boom"}}
        if mode == "429":
            return 429, {"Retry-After": "60"}, {"error": {"code": 429, "message": "quota"}}
        if mode == "garbage":
            return FakeGemini.text_response("definitely not json")(model, style, body)
        return super().respond(model, style, body)


class SteerableSupabase(FakeSupabase):
    def next_failure(self):
        n = int(read("supabase_fail", "0") or 0)
        if n > 0:
            open(os.path.join(FAKE_DIR, "supabase_fail"), "w").write(str(n - 1))
            return 500
        return None


if __name__ == "__main__":
    gemini_port, storage_port, key = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    SteerableGemini(gemini_port)
    SteerableSupabase(key, storage_port)
    print(f"fake services ready: gemini :{gemini_port} supabase :{storage_port}", flush=True)
    while True:
        time.sleep(1)
