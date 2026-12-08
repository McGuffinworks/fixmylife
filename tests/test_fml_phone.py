"""The phone app server: words into a box, send, answer, its voice, and the memory. Fake pad and fake model."""
import importlib.util, json, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sp = importlib.util.spec_from_file_location("fml_phone", Path(__file__).resolve().parent.parent / "tools/fml_phone.py")
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)
PAD_SEEN = []


class Pad(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        PAD_SEEN.append((self.path.split("?")[0], raw))
        self.send_response(200); self.end_headers()
        self.wfile.write(b"MP3BYTES" if self.path == "/api/mp3" else json.dumps({"text": "words from my voice"}).encode())


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_port}"


class Phone(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.v = self.tmp / "vault"
        (self.v / "AI/memory").mkdir(parents=True)
        (self.v / "AI/memory/MEMORY.md").write_text("---\nx: 1\n---\n## What I want\n- juggle (2026-12-01)\n")
        fake = self.tmp / "fake_fml.py"
        fake.write_text("import sys\nprint('ANSWER to ' + sys.argv[sys.argv.index('--text') + 1] + '\\n\\n-> /x  (1s, fake)')\n")
        M.FML, M.AUDIO = fake, self.tmp / "audio"
        self.pad, pad_url = serve(Pad)
        M.App.log = None
        self.app = M.App(self.v, pad_url, "KEY")
        h = M.make_handler(self.app)
        h.log_message = lambda *a: None
        self.srv, self.url = serve(h)

    def tearDown(self):
        for s in (self.srv, self.pad):
            s.shutdown(); s.server_close()

    def call(self, path, body=None, key="KEY"):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, headers={"X-Key": key})
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return json.loads(raw) if r.headers["Content-Type"].startswith("application/json") else raw

    def inbox(self):
        return list((self.v / "Inbox").glob("*.md")) if (self.v / "Inbox").exists() else []

    def test_voice_goes_to_the_box_not_to_the_vault(self):
        self.assertEqual(self.call("/api/hear?lang=en", b"audio")["text"], "words from my voice")
        self.assertEqual(self.inbox(), [])

    def test_send_saves_and_answers(self):
        job = self.call("/api/say", {"text": "hello there", "model": "fake"})
        for _ in range(100):
            j = self.call("/api/job/" + job["id"])
            if j["state"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual((j["state"], j["answer"]), ("done", "ANSWER to hello there"))
        self.assertIn("hello there", self.inbox()[0].read_text())

    def test_voice_of_an_answer(self):
        self.assertEqual(self.call("/api/mp3", {"text": "**Eat** [guess]", "lang": "en"}), b"MP3BYTES")
        self.assertEqual(json.loads(PAD_SEEN[-1][1]), {"text": "Eat", "lang": "en"})

    def test_history_and_memory(self):
        (self.v / "Inbox").mkdir()
        (self.v / "Inbox/2026-12-01-100000 memo.md").write_text("old words\n")
        d = self.call("/api/history")
        self.assertEqual(d["said"][0]["text"], "old words")
        self.assertIn("juggle", d["memory"])

    def test_plan_ping_and_answer(self):
        P = M.module("fml_ping", M.HERE / "fml_ping.py")
        sent = []
        self.app.pings = P.Pings(self.tmp / "ping", post=lambda url, body, headers: (sent.append(url), 201)[1])
        self.call("/api/push/subscribe", {"subscription": {"endpoint": "https://web.push.apple.com/z", "keys": {
            "p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
            "auth": "BTBZMqHH6r4Tts7J_aSIgg"}}})
        self.assertEqual(self.call("/api/plan")["phones"], 1)
        self.assertEqual(self.call("/api/plan/test", {})["sent"], 1)
        self.assertEqual(self.call("/api/plan", {"text": "open the book", "at": "23:59"})["plan"]["state"], "waiting")
        self.assertEqual(self.inbox(), [])
        self.assertEqual(self.call("/api/plan/answer", {"done": False})["plan"]["state"], "not yet")
        self.assertIn("open the book", self.inbox()[0].read_text())
        self.assertIn("not yet", self.inbox()[0].read_text())
        with self.assertRaises(urllib.error.HTTPError):
            self.call("/api/plan/test", {}, key="nope")
        self.assertIn(b"showNotification", self.call("/sw.js", key=""))
        self.assertEqual(self.call("/api/seen?w=shown", b"", key=""), {})   # the phone's "it arrived", no key needed

    def test_wrong_key_is_refused(self):
        for path, body in (("/api/history", None), ("/api/say", {"text": "x"}), ("/api/mp3", {"text": "x"}), ("/api/hear", b"x")):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.call(path, body, key="nope")
            self.assertEqual(e.exception.code, 401)


if __name__ == "__main__":
    unittest.main()
