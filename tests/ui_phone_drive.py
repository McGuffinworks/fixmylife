#!/usr/bin/env python3
"""Open the phone page in a real browser engine (WebKit, offscreen) and press things.
Fake microphone, fake speech pad, fake model, fake pings, temp vault.

    python3 tests/ui_phone_drive.py [shot.png]
"""
import importlib.util, json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2

HERE = Path(__file__).resolve().parent
sp = importlib.util.spec_from_file_location("fml_phone", HERE.parent / "tools/fml_phone.py")
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)

FAKE_MIC = """
window.__level = 1;
window.MediaRecorder = class { constructor(){ this.state='inactive'; this.mimeType='audio/mp4'; }
  start(){ this.state='recording'; }
  stop(){ this.state='inactive'; setTimeout(() => { this.ondataavailable({data: new Blob(['x'])}); this.onstop(); }, 50); } };
Object.defineProperty(navigator, 'mediaDevices', {configurable: true,
  value: {getUserMedia: async () => ({getTracks: () => [{stop(){}}]})}});
window.AudioContext = window.webkitAudioContext = function(){ return {
  createAnalyser: () => ({fftSize: 512, getByteTimeDomainData: b => b.fill(128 + window.__level)}),
  createMediaStreamSource: () => ({connect(){}, disconnect(){}}), resume(){}, suspend(){} }; };
"""
HELP = """
const $ = id => document.getElementById(id);
const touch = (type, y = 400) => $('rec').dispatchEvent(new PointerEvent(type, {bubbles: true, clientY: y, pointerId: 1}));
const cards = () => document.querySelectorAll('#answers .card').length;
const big = () => $('rec').textContent;
const open = id => !$(id).classList.contains('hide');
"""


class Pad(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"text": "words from my voice"}).encode())


def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def main():
    shot = sys.argv[1] if len(sys.argv) > 1 else None
    tmp = Path(tempfile.mkdtemp())
    fake = tmp / "fake_fml.py"
    fake.write_text("print('A short answer.')\n")
    M.FML, M.AUDIO = fake, tmp / "audio"
    pad = serve(Pad)
    app = M.App(tmp / "vault", f"http://127.0.0.1:{pad.server_port}", "KEY")
    app.pings = M.module("fml_ping", M.HERE / "fml_ping.py").Pings(tmp / "ping", post=lambda *a: 201)
    handler = M.make_handler(app)
    handler.log_message = lambda *a: None
    srv = serve(handler)

    memos = lambda: [f.read_text() for f in (tmp / "vault/Inbox").glob("*.md")] if (tmp / "vault/Inbox").exists() else []
    # (name or None, script, ms to wait after it, check that must be true)
    steps = [
        ("set a plan", "$('plantext').value='After breakfast, I open the book'; $('plantime').value='23:59'; $('planset').click()",
         1500, "$('planinfo').textContent.includes('open the book') && open('asking')"),
        ("tap Done", "$('did').click()", 1500, "$('planinfo').textContent.startsWith('Done:') && !open('asking')"),
        ("tap starts recording, with check / cancel", "$('aloud').checked=false; window.__n=cards(); touch('pointerdown'); touch('pointerup')",
         900, "big().startsWith('Tap to SEND') && open('recrow')"),
        ("second tap sends", "touch('pointerdown'); touch('pointerup')", 4500, "cards() === window.__n + 1"),
        ("holding shows let go to send", "window.__n=cards(); touch('pointerdown')", 900, "big() === 'Let go to SEND'"),
        ("letting go sends", "touch('pointerup')", 4500, "cards() === window.__n + 1"),
        (None, "window.__n=cards(); touch('pointerdown')", 900, "true"),
        ("slide up and let go cancels", "touch('pointermove', 200); touch('pointerup', 200)", 2000,
         "cards() === window.__n && !$('txt').value && big() === 'Hold or tap to talk'"),
        (None, "window.__n=cards(); touch('pointerdown'); touch('pointerup')", 600, "true"),
        ("check words first fills the box, sends nothing", "$('check').click()", 2000,
         "cards() === window.__n && $('txt').value === 'words from my voice'"),
        (None, "$('clear').click(); for (let i = 0; i < 4 && !$('pausebtn').textContent.includes('1.5'); i++) $('pausebtn').click()",
         200, "true"),
        ("call listens", "window.__n=cards(); $('callbtn').click()", 900, "big().includes('just talk')"),
        (None, "window.__level=20", 900, "true"),
        ("call sends after the pause, by itself", "window.__level=1", 6000, "cards() === window.__n + 1"),
        ("call listens again", "", 1500, "big().includes('just talk')"),
        ("hang up", "$('callbtn').click()", 1500, "big() === 'Hold or tap to talk' && cards() === window.__n + 1"),
    ]
    results, loop = [], GLib.MainLoop()

    manager = WebKit2.UserContentManager()
    manager.add_script(WebKit2.UserScript(FAKE_MIC, WebKit2.UserContentInjectedFrames.TOP_FRAME,
                                          WebKit2.UserScriptInjectionTime.START, None, None))
    win = Gtk.OffscreenWindow()
    win.set_default_size(390, 900)
    view = WebKit2.WebView.new_with_user_content_manager(manager)
    win.add(view)
    win.show_all()

    def js(script, then):
        def got(v, res):
            try:
                then(v.evaluate_javascript_finish(res).to_boolean())
            except GLib.Error as e:
                print("script error:", e.message)
                then(False)
        view.evaluate_javascript("(() => {" + HELP + script + "})()", -1, None, None, None, got)

    def snapshot():
        def got(v, res):
            v.get_snapshot_finish(res).write_to_png(shot)
            loop.quit()
        view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, got)

    def step(i):
        if i == len(steps):
            return snapshot() if shot else loop.quit()
        name, do, wait, check = steps[i]

        def checked(ok):
            if name:
                results.append((name, ok))
            step(i + 1)
        js(do + "; return true", lambda _: GLib.timeout_add(wait, lambda: js("return " + check, checked) and False))

    def loaded(v, event):
        if event == WebKit2.LoadEvent.FINISHED:
            GLib.timeout_add(1500, lambda: step(0) and False)

    view.connect("load-changed", loaded)
    view.load_uri(f"http://127.0.0.1:{srv.server_port}/?t=KEY")
    GLib.timeout_add_seconds(80, loop.quit)
    loop.run()
    results.append(("answers and the plan result saved as memos",
                    any("Result: done" in m for m in memos()) and sum("words from my voice" in m for m in memos()) == 3))
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
    srv.shutdown(); pad.shutdown()
    want = sum(1 for s in steps if s[0]) + 1
    return 0 if len(results) == want and all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
