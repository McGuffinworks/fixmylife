# Set up FixmyLife with your AI

**You:** open this folder in an AI coding agent that can run commands (Claude Code, Codex, Gemini CLI…) and paste:

> Read SETUP-WITH-AI.md and set up FixmyLife on my computer. Ask me before you download, install or switch anything on.

Everything below is for the agent.

---

## Rules

1. Ask before downloading, installing, using admin rights or adding anything that starts by itself.
2. The server stays on `127.0.0.1`. Never open port 8120 to a network or the internet.
3. The link holds a secret key. Do not put it in files, logs, screenshots or messages.
4. The user's notes are private. Never commit, upload or share the vault.
5. Their words go to a cloud model only after they say yes to that, knowing what it means.
6. The model call has no hands. If a command-line agent is used as the model, every tool must be switched off,
   because it is fed spoken words and notes. `tests/test_fml_safe.py` checks this for `claude`.
7. Keep `LICENSE`, `FINGERPRINT.txt` and the "Created by McGuffin" notices.
8. Talk to the user in short, plain words. One step at a time.

## What is here

| File | What it does |
|------|--------------|
| `tools/fml_phone.py` | the server and the app (port 8120) |
| `tools/fml.py` | asks the model; keeps the memory |
| `tools/fml_ping.py` | the plan and the phone pings (web push) |
| `phone/phone.html`, `phone/sw.js` | the app screen and the ping receiver |
| `loops/models.json` | which model to use |
| `starter-vault/` | an empty folder of notes to copy |
| `demo/demo.py` | the app with a made-up person |

`start.py` (or `start-windows.bat`, `start-mac.command`) does steps 2, 4 and 5. Built on one Linux laptop with
Python 3.14. **Not yet tried on a real Windows computer or Mac.**
The parts above use only Python and the browser, plus `cryptography` for pings, so they are expected to work.
Prove it with the checks below and fix what fails.

## 1. Look first

Write down: operating system, Python version, RAM, graphics chip, free disk. Ask the user:

- Only this computer, or also a phone? Which phone?
- A model on this computer (private, needs RAM) or a cloud model (their words leave the computer)?
- Typing only, or voice too?

Show the plan with download sizes. Wait for a yes.

## 2. Python

Linux: the system `python3` plus the `python3-cryptography` package is enough. Or use a virtual environment.

macOS:

```
python3 -m venv .venv
.venv/bin/pip install cryptography
```

Windows (PowerShell):

```
py -m venv .venv
.venv\Scripts\pip install cryptography
```

Use that same Python for every command below. Without `cryptography` the app runs but pings are off.

Check: `python -m unittest discover tests`. All tests should pass before going on.

## 3. Model

Edit `loops/models.json`. The app asks for the model named `local` first.

**On this computer.** Any server with an OpenAI-style `/v1` address. Pick a model that fits the free RAM.

- llama.cpp server: `"base_url": "http://127.0.0.1:8080/v1"`
- Ollama: `"base_url": "http://localhost:11434/v1"`

Set `"model"` to the name the server uses.

**Cloud.** The `openrouter` entry reads the key from the `OPENROUTER_API_KEY` environment variable.
Set it where the server is started. Never write a key into a file here.
Replies read the user's private notes, so the app refuses cloud models until
`"allow_cloud_private": true`. Change it only after rule 5.
Do not wire a personal chat subscription into the app without reading that company's terms.

Pings work with no model at all.

## 4. Vault

Copy `starter-vault/` to a private place outside this folder. The user fills in `Wiki/me.md` in their own words.
Obsidian is strongly recommended: it is how the user reads and edits their own notes. Ask before installing it. The app still runs without it because the vault is just text files.

## 5. Start and prove it

```
python tools/fml_phone.py --vault "/full/path/to/the/vault"
```

Open the printed link in a browser on this computer. Then, with the user:

1. Type a sentence and press **Send**. An answer appears.
2. A new file is in the vault's `Inbox/`.
3. Set a plan two minutes ahead with **Ping me**, press **Turn on pings**, then **Test ping**.

## 6. Phone (only if wanted)

The phone needs an `https` address that only the user can reach. The author uses Tailscale.
Its free plan is for **non-commercial use only** (tailscale.com/pricing, read December 2026).

```
tailscale serve --bg 8120
```

Never use `tailscale funnel`: that is public.

iPhone: install Tailscale and sign in. Open the `https` address with `/?t=KEY` in Safari,
Share, **Add to Home Screen**. Open it from the new icon, press **Turn on pings**, then **Test ping**.
Android uses the same steps in Chrome; it has not been tried.

## 7. Keep it running (ask first)

Pings are sent by this computer, so it must be **on and awake**. To start with the computer:
systemd user service (Linux), launchd agent (macOS), Task Scheduler (Windows).

## 8. Voice (only if wanted)

The app expects a speech server on `127.0.0.1:8101` with `/api/hear` and `/api/mp3`.
[Speech Pad](https://github.com/McGuffinworks/speech-pad) has both; follow its own `SETUP-WITH-AI.md`.
Without it, typing works and the voice buttons report an error.

## If something fails

| Seen | Likely cause |
|------|--------------|
| "reads your memos/day notes (private)" | cloud model with `allow_cloud_private` still false |
| "pings are off" at start | `cryptography` missing in this Python |
| No ping on iPhone | not opened from the Home Screen icon, or the computer is asleep |
| Mic not allowed on the phone | the address is not `https` |
| "set the OPENROUTER_API_KEY environment variable" | key not set where the server was started |

## Done when

The tests pass, the user sends a sentence and gets an answer, and a test ping arrives where they want it.
Write what you changed, and what was not tested, into `MACHINE.md` (it stays on this computer).
