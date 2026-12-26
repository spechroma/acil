#!/usr/bin/env python3
"""llama-server'ı Pi 4 hızında gösterir: arayüzde beklemeyi denemek içindir, hız ölçümü değildir.

  LLAMA_SERVER=$PWD/araclar/yavas_model.py GERCEK_SERVER=$PWD/.yerel/llama-server \
    .venv/bin/uvicorn --factory acil.app:create_app --port 8080

Yanıtı gerçek model üretir; okuma, yazma ve yükleme süreleri aşağıdaki değerlere uzatılır.
"""

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOAD = float(os.environ.get("YUKLEME_SN", 15))
READ = float(os.environ.get("OKUMA_HIZI", 5.5))  # token/sn
WRITE = float(os.environ.get("YAZMA_HIZI", 2.5))

args = sys.argv[1:]
at = args.index("--port") + 1
port = int(args[at])
args[at] = str(port + 1)
real = f"http://127.0.0.1:{port + 1}"
server = subprocess.Popen([os.environ.get("GERCEK_SERVER", "llama-server"), *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
started = time.monotonic()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        ready = time.monotonic() - started > LOAD
        try:
            urllib.request.urlopen(real + self.path, timeout=2)
        except OSError:
            ready = False
        self.send_response(200 if ready else 503)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        request = urllib.request.Request(real + self.path, json.dumps({**body, "stream": False}).encode(), {"Content-Type": "application/json"})
        begin = time.monotonic()
        reply = json.load(urllib.request.urlopen(request, timeout=300))
        text, used = reply["choices"][0]["message"]["content"], reply["timings"]
        time.sleep(max(0, used["prompt_n"] / READ - (time.monotonic() - begin)))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        count = max(1, used["predicted_n"])
        size = max(1, round(len(text) / count))
        try:
            for i in range(0, len(text), size):
                event = {"choices": [{"delta": {"content": text[i:i + size]}}]}
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                self.wfile.flush()
                time.sleep(1 / WRITE)
            self.wfile.write(b"data: [DONE]\n\n")
        except BrokenPipeError:
            pass  # kullanıcı durdurdu


def stop(*_):
    server.terminate()
    server.wait()
    os._exit(0)


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
