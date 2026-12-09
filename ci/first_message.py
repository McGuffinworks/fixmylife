#!/usr/bin/env python3
"""Real check of a first use: start.py, the app, one message to a stand-in model, one plan."""
import datetime as dt, json, os, subprocess, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ANSWER = "Abre el libro: una página. 📖"
SAID = "Sigo abriendo vídeos — ¿qué hago? 🙂"


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = json.dumps({"choices": [{"message": {"content": ANSWER}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


model = ThreadingHTTPServer(("127.0.0.1", 8080), Model)       # where loops/models.json looks for "local"
threading.Thread(target=model.serve_forever, daemon=True).start()
home = Path(tempfile.mkdtemp())
env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), FIXMYLIFE_VAULT=str(home / "vault"), FIXMYLIFE_PORT="8199")
app = subprocess.Popen([sys.executable, str(HERE / "start.py"), "--yes", "--no-open"], env=env)


def call(path, data=None):
    key = (home / ".config/fml-phone/key").read_text().strip()
    req = urllib.request.Request("http://127.0.0.1:8199" + path, data=None if data is None else json.dumps(data).encode(),
                                 headers={"X-Key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


try:
    for _ in range(300):
        try:
            call("/api/models")
            break
        except Exception:
            assert app.poll() is None, "start.py stopped"
            time.sleep(1)
    job = call("/api/say", {"text": SAID, "model": "local"})
    for _ in range(200):
        job = call("/api/job/" + job["id"])
        if job["state"] != "running":
            break
        time.sleep(0.3)
    assert job["state"] == "done" and ANSWER in job["answer"], job
    said = call("/api/history")["said"]
    assert said and SAID in said[0]["text"], said
    at = (dt.datetime.now() + dt.timedelta(hours=1)).strftime("%H:%M")
    plan = call("/api/plan", {"text": "After lunch, I read one page", "at": at})
    assert plan["plan"] and plan["key"], plan
    print("FIRST USE OK")
finally:
    app.terminate()
    app.wait(30)
    model.shutdown()
