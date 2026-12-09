#!/usr/bin/env python3
"""FixmylifeOS phone app server. Python standard library only.

Run on the laptop:   python3 tools/fml_phone.py
Then on the iPhone open the link it prints (with the ?t= key once), and "Add to Home Screen".

What it does:
- Memo: phone sends audio -> the speech pad (127.0.0.1:8101 /api/hear) turns it into text -> saved in vault Inbox/.
  Typed memos go straight to Inbox/. The audio is kept in phone/audio/ for a retry.
- Today: shows the latest morning rule and nightly close from AI/day/, and your problems from AI/problems.md.
- Ask: runs a loop with tools/fml.py (talkback, solve, morning, close) on the model you pick. Answers show on the phone.
- My one thing: pings the phone at a time you pick (tools/fml_ping.py); Done / Not yet is saved as a memo.

Safety:
- A secret key is needed for every request. It is made once and kept in ~/.config/fml-phone/key (only you can read it).
- Listens on your network (0.0.0.0:8120 by default). Outside home: use your VPN. Never forward this port on the router.
- The mic button needs https (iPhone rule). Without https: type, or upload a recording from Voice Memos / MacWhisper.
- fml.py keeps its own rules: memos and day notes never go to a cloud model unless you allow it.
"""
import argparse, datetime as dt, hmac, importlib.util, json, os, re, secrets, socket, subprocess, sys, threading, time, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FML = HERE / "fml.py"
PAGE = ROOT / "phone" / "phone.html"
WORKER = ROOT / "phone" / "sw.js"
AUDIO = ROOT / "phone" / "audio"
KEYFILE = Path.home() / ".config" / "fml-phone" / "key"
MAX_BYTES = 40_000_000
JOBS = {}
LOCK = threading.Lock()


def module(name, path):
    sp = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m

def now():
    return dt.datetime.now().astimezone()

def get_key():
    if KEYFILE.exists():
        return KEYFILE.read_text().strip()
    KEYFILE.parent.mkdir(parents=True, exist_ok=True)
    k = secrets.token_urlsafe(18)
    KEYFILE.write_text(k)
    os.chmod(KEYFILE, 0o600)
    return k

def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1)); ip = s.getsockname()[0]; s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def plain(md):
    """Answer text -> words worth hearing: no markdown, links or [source] labels."""
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", md)
    s = re.sub(r"\[(source|your take|tested|guess)\]", "", s, flags=re.I)
    s = re.sub(r"[*_`#>]+", "", s)
    return " ".join(s.split())

def safe_name(s, n=50):
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", s)[:n] or "memo"


class App:
    def __init__(self, vault, pad, key):
        self.vault, self.pad, self.key = vault, pad.rstrip("/"), key
        self.pings = None                     # set in main(); needs python3-cryptography

    # --- one plan and its pings ---
    def ping(self, path, d=None):
        if not self.pings:
            raise ValueError("pings are not available on this laptop")
        if path == "/api/push/subscribe":
            self.pings.subscribe(d.get("subscription") or {})
        elif path == "/api/plan/test":
            return {"sent": self.pings.send("Test ping", "Pings work.")}
        elif path == "/api/plan/answer":
            p = self.pings.answer(bool(d.get("done")))
            self.save_memo(f"My one thing: {p['text']}\nResult: {p['state']}.", "memo", "phone-plan")
        elif d is not None:
            self.pings.set_plan(str(d.get("text", "")), str(d.get("at", "")))
        return {"plan": self.pings.plan(), "key": self.pings.public_key(), "phones": len(self.pings.subs())}

    # --- voice of an answer, history, memory ---
    def mp3(self, text, lang):
        req = urllib.request.Request(f"{self.pad}/api/mp3", data=json.dumps({"text": plain(text), "lang": lang}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()

    def history(self):
        f = module("fml_engine", HERE / "fml.py")
        note = self.vault / "AI" / "memory" / "MEMORY.md"
        return {"said": f.said(self.vault, 20),
                "memory": f.body(note.read_text(encoding="utf-8", errors="replace")).strip() if note.exists() else ""}

    # --- memo ---
    def hear(self, blob, lang):
        req = urllib.request.Request(f"{self.pad}/api/hear?lang={lang}", data=blob, method="POST",
                                     headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:            # the pad explains why in its reply body
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error", "")
            except Exception:
                msg = ""
            raise RuntimeError(f"pad said ({e.code}): {msg or 'no reason given'}")

    def save_memo(self, text, kind="memo", source="phone"):
        t = now()
        inbox = self.vault / "Inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        f = inbox / f"{t:%Y-%m-%d-%H%M%S} {kind}.md"
        i = 2
        while f.exists():                                   # never overwrite a memo
            f = inbox / f"{t:%Y-%m-%d-%H%M%S} {kind} {i}.md"; i += 1
        f.write_text(f"---\ntype: {kind}\ncreated: {t.isoformat(timespec='seconds')}\nsource: {source}\n---\n{text.strip()}\n",
                     encoding="utf-8")
        return f

    # --- today ---
    def latest(self, folder, pattern):
        d = self.vault / folder
        files = sorted(d.glob(pattern), key=lambda p: p.stat().st_mtime) if d.is_dir() else []
        if not files:
            return None
        f = files[-1]
        txt = f.read_text(encoding="utf-8", errors="replace")
        if txt.startswith("---"):
            end = txt.find("\n---", 3)
            txt = txt[end + 4:] if end != -1 else txt
        return {"file": f.name, "text": txt.strip()[:4000]}

    def today(self):
        probs = self.vault / "AI" / "problems.md"
        memos = sorted((self.vault / "Inbox").glob(f"{now():%Y-%m-%d}*.md")) if (self.vault / "Inbox").is_dir() else []
        return {"morning": self.latest("AI/day", "*morning*.md"), "close": self.latest("AI/day", "*close*.md"),
                "problems": probs.read_text(encoding="utf-8")[:3000] if probs.exists() else "",
                "memos_today": len(memos)}

    def models(self):
        try:
            data = json.loads((Path(os.environ.get("FIXMYLIFE_LOOPS") or ROOT / "loops") / "models.json").read_text(encoding="utf-8"))
            return [{"name": m["name"], "where": m["where"]} for m in data["models"]]
        except Exception as e:
            return [{"name": f"error: {e}", "where": "?"}]

    # --- ask (runs fml.py in the background) ---
    def run_loop(self, loop, model, text="", take="", allow_private=False):
        if loop not in {"talkback", "solve", "morning", "close", "reply", "memory"}:
            raise ValueError("unknown loop")
        cmd = [sys.executable, "-I", "-X", "utf8", str(FML), "--vault", str(self.vault), "run", loop, "--model", model]
        if loop == "talkback":
            if not text.strip():
                raise ValueError("write or say the idea first")
            cmd += ["--text", text, "--take", take or "(no take)"]
        elif loop == "reply":
            if not text.strip():
                raise ValueError("write or say something first")
            cmd += ["--text", text]
        elif loop == "solve":
            if text.strip():
                cmd += ["--problem", text]
        if allow_private:
            cmd += ["--allow-cloud-private"]
        jid = secrets.token_hex(4)
        with LOCK:
            JOBS[jid] = {"id": jid, "loop": loop, "model": model, "state": "running", "started": time.time(), "answer": ""}

        def work():
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
                out = (r.stdout or "").strip() if r.returncode == 0 else ((r.stderr or r.stdout or "").strip() or f"exit {r.returncode}")
                state = "done" if r.returncode == 0 else "error"
                out = re.sub(r"\n\n-> .*$", "", out, flags=re.S).strip()
            except Exception as e:
                out, state = str(e), "error"
            with LOCK:
                JOBS[jid].update(state=state, answer=out[-6000:], seconds=round(time.time() - JOBS[jid]["started"]))

        threading.Thread(target=work, daemon=True).start()
        return JOBS[jid]


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            line = re.sub(r"\?\S*", "", fmt % args)        # the key is in the query: never log it
            sys.stderr.write(f"{now():%H:%M:%S} {self.address_string()} {line}\n")

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _authed(self, qs):
            k = self.headers.get("X-Key") or qs.get("t", [""])[0]
            return hmac.compare_digest(k.encode(), app.key.encode())

        def do_GET(self):
            u = urlparse(self.path); qs = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/sw.js":                  # the phone fetches this without the key; it holds nothing private
                return self._send(200, WORKER.read_bytes(), "application/javascript; charset=utf-8")
            if u.path == "/manifest.json":
                start = "/?t=" + app.key if self._authed(qs) else "/"   # home-screen app keeps the key
                return self._json(200, {"name": "FixmylifeOS", "short_name": "FML", "start_url": start, "display": "standalone",
                                        "background_color": "#111111", "theme_color": "#111111"})
            if not self._authed(qs):
                return self._json(401, {"error": "wrong or missing key"})
            if u.path == "/api/today":
                return self._json(200, app.today())
            if u.path == "/api/plan":
                try:
                    return self._json(200, app.ping(u.path))
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
            if u.path == "/api/history":
                return self._json(200, app.history())
            if u.path == "/api/models":
                return self._json(200, app.models())
            if u.path.startswith("/api/job/"):
                with LOCK:
                    j = JOBS.get(u.path.rsplit("/", 1)[-1])
                return self._json(200 if j else 404, j or {"error": "no such job"})
            return self._json(404, {"error": "not found"})

        def do_POST(self):
            u = urlparse(self.path); qs = parse_qs(u.query)
            if u.path == "/api/seen":              # the phone saying a ping arrived; only logged, nothing stored
                self.log_message("ping on the phone: %s", "shown" if qs.get("w") == ["shown"] else "could not show")
                return self._json(200, {})
            if not self._authed(qs):
                return self._json(401, {"error": "wrong or missing key"})
            n = int(self.headers.get("Content-Length", "0") or 0)
            if n < 0 or n > MAX_BYTES:
                return self._json(413, {"error": "too large (max about 15 min of audio)"})
            raw = self.rfile.read(n) if n else b""
            try:
                if u.path == "/api/memo/audio":
                    AUDIO.mkdir(parents=True, exist_ok=True)
                    kind = qs.get("kind", ["memo"])[0] if qs.get("kind", ["memo"])[0] in ("memo", "close") else "memo"
                    a = AUDIO / f"{now():%Y-%m-%d-%H%M%S}-{kind}.audio"
                    a.write_bytes(raw)
                    try:
                        res = app.hear(raw, qs.get("lang", ["en"])[0])
                    except Exception as e:
                        return self._json(502, {"error": f"speech pad not reachable or failed: {e}. Audio kept: {a.name}"})
                    text = (res.get("text") or "").strip()
                    if not text:
                        return self._json(200, {"text": "", "note": res.get("note") or res.get("error") or "no speech heard"})
                    f = app.save_memo(text, kind, "phone-voice")
                    return self._json(200, {"text": text, "saved": f.name})
                if u.path == "/api/hear":                          # words for the box; nothing is saved to the vault
                    AUDIO.mkdir(parents=True, exist_ok=True)
                    a = AUDIO / f"{now():%Y-%m-%d-%H%M%S}-take.audio"
                    a.write_bytes(raw)
                    try:
                        res = app.hear(raw, "es" if qs.get("lang") == ["es"] else "en")
                    except Exception as e:
                        return self._json(502, {"error": f"speech pad not reachable or failed: {e}. Audio kept: {a.name}"})
                    return self._json(200, {"text": (res.get("text") or "").strip(),
                                            "note": res.get("note") or res.get("error") or ""})
                if u.path == "/api/say":
                    d = json.loads(raw.decode("utf-8") or "{}")
                    text = str(d.get("text", "")).strip()[:6000]
                    if not text:
                        return self._json(400, {"error": "empty"})
                    app.save_memo(text, "memo", "phone")
                    return self._json(200, app.run_loop("reply", str(d.get("model") or "local"), text))
                if u.path == "/api/mp3":
                    d = json.loads(raw.decode("utf-8") or "{}")
                    try:
                        blob = app.mp3(str(d.get("text", ""))[:6000], "es" if d.get("lang") == "es" else "en")
                    except Exception as e:
                        return self._json(502, {"error": f"the speech pad could not make the voice: {e}"})
                    return self._send(200, blob, "audio/mpeg")
                if u.path == "/api/memo/text":
                    d = json.loads(raw.decode("utf-8") or "{}")
                    text = str(d.get("text", "")).strip()
                    if not text:
                        return self._json(400, {"error": "empty memo"})
                    kind = d.get("kind") if d.get("kind") in ("memo", "close", "take") else "memo"
                    f = app.save_memo(text, kind, "phone-text")
                    return self._json(200, {"text": text, "saved": f.name})
                if u.path in ("/api/push/subscribe", "/api/plan", "/api/plan/test", "/api/plan/answer"):
                    return self._json(200, app.ping(u.path, json.loads(raw.decode("utf-8") or "{}")))
                if u.path == "/api/ask":
                    d = json.loads(raw.decode("utf-8") or "{}")
                    j = app.run_loop(str(d.get("loop", "")), str(d.get("model", "")), str(d.get("text", "")),
                                     str(d.get("take", "")), bool(d.get("allow_private")))
                    return self._json(200, j)
            except ValueError as e:
                return self._json(400, {"error": str(e)})
            return self._json(404, {"error": "not found"})
    return H


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--vault", type=Path, default=Path.home() / "Documents" / "Obsidian Vault")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8120)
    ap.add_argument("--pad", default="http://127.0.0.1:8101")
    a = ap.parse_args(argv)
    app = App(a.vault.expanduser(), a.pad, get_key())
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(app))
    try:
        app.pings = module("fml_ping", HERE / "fml_ping.py").Pings(KEYFILE.parent)
        threading.Thread(target=app.pings.run_forever, daemon=True).start()
    except ImportError as e:
        print(f"pings are off: {e}")
    ip = lan_ip() if a.host == "0.0.0.0" else a.host
    print(f"FixmylifeOS phone app on http://{ip}:{a.port}/?t={app.key}")
    print("Open that link once on the iPhone, then Share -> Add to Home Screen. Keep the key private.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
