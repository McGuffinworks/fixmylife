#!/usr/bin/env python3
"""A safe copy of the app to SHOW PEOPLE: a made-up person ("Sam"), pretend notes, pretend pings.
Your own words are never loaded. Real answers come from the model you pick; voice uses the speech pad if it runs.

    python3 demo/demo.py               opens it in the browser
    python3 demo/demo.py --shots       (re)make the pictures in demo/shots/
"""
import datetime as dt, importlib.util, json, os, sys, tempfile, threading, webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sp = importlib.util.spec_from_file_location("fml_phone", HERE.parent / "tools/fml_phone.py")
M = importlib.util.module_from_spec(sp)
sp.loader.exec_module(M)

SAID = [("I keep opening videos when I sit down to study.",
         "Pick one tiny start: open the book and read one page. Videos can wait ten minutes.\n\nWhat time do you sit down?"),
        ("I had breakfast and the morning felt easier.",
         "Good to know. That goes under what works. Same plan tomorrow?"),
        ("I forgot my plan yesterday.",
         "That is the plan's miss, not yours. Let the ping carry it: pick a time you are usually at your desk.")]
MEMORY = """## What I want
- Start studying without losing the morning ({d1})

## What I tried
- Reading rules in the morning ({d1})

## What works
- Breakfast first, then one page ({d2})

## What does not work
- A rule that only lives in my head ({d3})

## Open questions
- Is 9:00 or 10:00 the better ping? ({d3})
"""


def pretend_vault(root):
    v = root / "vault"
    for d in ("Inbox", "AI/replies", "AI/memory", "Wiki"):
        (v / d).mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    for i, (said, answer) in enumerate(SAID):
        day = today - dt.timedelta(days=len(SAID) - i)
        (v / "Inbox" / f"{day}-090000 memo.md").write_text(said + "\n", encoding="utf-8")
        (v / "AI/replies" / f"{day}-090030 reply.md").write_text(answer + "\n", encoding="utf-8")
    days = {f"d{i + 1}": today - dt.timedelta(days=len(SAID) - i) for i in range(len(SAID))}
    (v / "AI/memory/MEMORY.md").write_text(MEMORY.format(**days), encoding="utf-8")
    (v / "AI/memory/_read.txt").write_text("".join(p.name + "\n" for p in (v / "Inbox").glob("*.md")), encoding="utf-8")
    (v / "Wiki/me.md").write_text("Sam is a made-up student who finds it hard to get started.\n", encoding="utf-8")
    return v


def start(port=0):
    """-> (server, app). Everything lives in a new temporary folder."""
    root = Path(tempfile.mkdtemp(prefix="fml-demo-"))
    M.AUDIO = root / "audio"
    app = M.App(pretend_vault(root), "http://127.0.0.1:8101", "demo")
    app.pings = M.module("fml_ping", M.HERE / "fml_ping.py").Pings(root / "ping", post=lambda *a: 201)
    now = dt.datetime.now().astimezone().isoformat()
    app.pings.dir.mkdir(parents=True, exist_ok=True)          # the plan has "just pinged", so Done can be shown
    (app.pings.dir / "plan.json").write_text(json.dumps(
        {"text": "After breakfast, I read one page", "at": now, "state": "pinged", "pinged": now}), encoding="utf-8")
    handler = M.make_handler(app)
    handler.log_message = lambda *a: None
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, app


def shots():
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2

    (HERE / "shots").mkdir(exist_ok=True)
    srv, app = start()
    tidy = "document.getElementById('pinghelp').textContent='';document.getElementById('plantext').value='';"
    pages = [("1-plan", 640, tidy + "document.getElementById('plantime').value='09:00'"),
             ("2-talk", 1100, tidy + "scrollTo(0, document.getElementById('rec').offsetTop - 16)"),
             ("3-memory", 760, tidy + "const d=document.getElementById('memdet'); d.open=true; scrollTo(0, d.offsetTop - 16)")]
    win = Gtk.OffscreenWindow()
    view = WebKit2.WebView()
    win.add(view)
    win.show_all()
    loop, todo = GLib.MainLoop(), list(pages)

    def take(name):
        def got(v, res):
            v.get_snapshot_finish(res).write_to_png(str(HERE / "shots" / f"{name}.png"))
            print("picture:", name)
            next_page()
        view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, got)

    def next_page():
        if not todo:
            return loop.quit()
        name, height, script = todo.pop(0)
        win.resize(390, height)
        view.set_size_request(390, height)

        def loaded(v, event):
            if event == WebKit2.LoadEvent.FINISHED:
                v.disconnect(handle)
                GLib.timeout_add(1500, lambda: view.evaluate_javascript(script + ";true", -1, None, None, None, None)
                                 or GLib.timeout_add(600, lambda: take(name)) and False)
        handle = view.connect("load-changed", loaded)
        view.load_uri(f"http://127.0.0.1:{srv.server_port}/?t=demo")

    next_page()
    GLib.timeout_add_seconds(60, loop.quit)
    loop.run()
    srv.shutdown()


def main():
    if "--shots" in sys.argv:
        return shots()
    url = "http://127.0.0.1:8121/?t=demo"
    try:
        srv, _ = start(8121)
    except OSError:                                         # already running: just show it
        return webbrowser.open(url)
    print(f"DEMO (made-up person): {url}\nStop it with Ctrl+C. It stops by itself after 3 hours.")
    webbrowser.open(url)
    try:
        threading.Event().wait(3 * 3600)
    except KeyboardInterrupt:
        pass
    srv.shutdown()


if __name__ == "__main__":
    main()
