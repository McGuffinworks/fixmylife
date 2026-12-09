#!/usr/bin/env python3
"""Start FixmyLife on Windows, Mac or Linux. Asks before it installs or creates anything.

    python start.py          (--yes answers yes to every question, --no-open leaves the browser closed)

Your notes folder is ~/FixmyLife-vault, or set FIXMYLIFE_VAULT.
"""
import os, signal, subprocess, sys, threading, time, venv, webbrowser, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT = Path(os.environ.get("FIXMYLIFE_VAULT", Path.home() / "FixmyLife-vault")).expanduser()
PORT = int(os.environ.get("FIXMYLIFE_PORT", "8120"))
KEY = Path.home() / ".config" / "fml-phone" / "key"


def yes(question):
    return "--yes" in sys.argv or input(question + " [y/N] ").strip().lower().startswith("y")


def has_cryptography(python):
    return subprocess.run([python, "-c", "import cryptography"], capture_output=True).returncode == 0


def pick_python():
    local = HERE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if local.exists():
        return str(local)
    if has_cryptography(sys.executable):
        return sys.executable
    if not yes("Pings need the 'cryptography' package. Install it into this folder (.venv)?"):
        print("Starting without pings.")
        return sys.executable
    venv.create(HERE / ".venv", with_pip=True)
    subprocess.run([str(local), "-m", "pip", "install", "cryptography"], check=True)
    return str(local)


def open_when_ready():
    for _ in range(60):
        time.sleep(0.5)
        if KEY.exists() and KEY.read_text().strip():
            time.sleep(1)
            webbrowser.open(f"http://127.0.0.1:{PORT}/?t={KEY.read_text().strip()}")
            return


def main():
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is needed.")
    python = pick_python()
    if not VAULT.is_dir():
        if not yes(f"Make your private notes folder at {VAULT}?"):
            sys.exit("No notes folder, so nothing to start.")
        shutil.copytree(HERE / "starter-vault", VAULT)
    print("To get answers, set your model in loops/models.json (see SETUP-WITH-AI.md). Pings work without one.")
    if "--no-open" not in sys.argv:
        threading.Thread(target=open_when_ready, daemon=True).start()
    app = subprocess.Popen([python, str(HERE / "tools/fml_phone.py"), "--vault", str(VAULT), "--port", str(PORT)])
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    try:
        sys.exit(app.wait())
    except KeyboardInterrupt:
        pass
    finally:
        if app.poll() is None:
            app.terminate()


if __name__ == "__main__":
    main()
