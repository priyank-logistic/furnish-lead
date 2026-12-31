"""Local test page for transcribe.py. Start it, then open http://localhost:8200

  .venv/bin/python server.py
"""
import argparse
import json
import re
import subprocess
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import transcribe

ROOT = Path(__file__).resolve().parent
PORT = 8200
MAX_BYTES = 500 * 1024 * 1024
JOBS = {}
WORKER = threading.Lock()  # one recording at a time, to fit in GPU memory


def run(job, path, args):
    with WORKER:
        try:
            job["stage"] = "starting"
            result = transcribe.process(path, args, lambda stage, done=0: job.update(stage=stage, done=done))
            job.update(stage="done", result=result)
        except (ValueError, subprocess.CalledProcessError):
            path.unlink(missing_ok=True)
            job.update(stage="error", error="This file could not be read as audio. Try another recording.")
        except Exception as err:
            traceback.print_exc()
            job.update(stage="error", error=f"Processing failed: {err}")


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Refuse other websites that try to reach this server through the browser."""
        if self.headers.get("Host") in (f"localhost:{PORT}", f"127.0.0.1:{PORT}"):
            return True
        self.reply(403, {"error": "Open this page at localhost."})
        return False

    def do_GET(self):
        if not self.local():
            return
        if self.path == "/":
            return self.reply(200, (ROOT / "index.html").read_bytes(), "text/html")
        job = JOBS.get(self.path.removeprefix("/jobs/"))
        self.reply(200, job) if job else self.reply(404, {"error": "Not found. The server may have restarted."})

    def do_POST(self):
        if not self.local():
            return
        # A custom header also stops other sites from posting here (it needs CORS approval).
        options = self.headers.get("X-Options")
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/jobs" or not options:
            return self.reply(400, {"error": "Bad request."})
        if not 0 < size <= MAX_BYTES:
            self.close_connection = True
            return self.reply(413, {"error": "The file is empty or larger than 500 MB."})
        try:
            options = json.loads(unquote(options))
            language = options.get("language") or None
            speakers = int(options.get("speakers", 2))
            names = [n.strip()[:60] for n in options.get("names", []) if n.strip()]
            name = Path(str(options["filename"]).replace("\\", "/")).name
            if language not in (None, "gu", "hi", "en") or not 0 <= speakers <= 10:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            self.close_connection = True
            return self.reply(400, {"error": "Bad options."})

        stem = re.sub(r"[^\w .-]", "_", Path(name).stem).strip(" .")[:80] or "recording"
        ext = re.sub(r"[^\w.]", "", Path(name).suffix)[:10]
        path = ROOT / "recordings" / f"{stem}_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:4]}{ext}"
        left = size
        with path.open("wb") as f:
            while left and (chunk := self.rfile.read(min(left, 1 << 20))):
                f.write(chunk)
                left -= len(chunk)
        if left:
            path.unlink()
            return
        key = uuid.uuid4().hex
        JOBS[key] = {"stage": "waiting", "done": 0}
        args = argparse.Namespace(language=language, speakers=speakers, names=names, device="auto")
        threading.Thread(target=run, args=(JOBS[key], path, args), daemon=True).start()
        self.reply(202, {"id": key})

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Open http://localhost:{PORT}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
