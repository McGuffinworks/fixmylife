# FixmyLife

Change your life gradually, one thing at a time, so that the change lasts. **Early test version.**

It is not only for changing one thing. The aim is to make behavioural change permanent over time, one small step after another.

Each step works like this: you pick one thing and a time. Your phone pings you. You answer *Done* or *Not yet*.
You can talk or type to it, and it keeps a short memory in plain text files you can read and edit.

Your notes live on your own computer, in an [Obsidian](https://obsidian.md) vault (a folder of text files).
**FixmyLife works best with Obsidian.** Install it (free for personal use) and open your vault with it, so you can read, search and edit what the app remembers. The app itself only needs the plain text files, but without Obsidian you lose the easy way to see and fix your own notes.

## The idea and the design

[![FixmyLife slides](presentation/slides/s-01.png)](PRESENTATION.md)

**[Read the presentation](PRESENTATION.md)** (19 slides, 3 minutes) · [Slides PDF](presentation/slides.pdf) · [One page PDF](presentation/one-page.pdf)

## Set it up

Install Python 3.10 or newer, then:

- **Windows:** double-click `start-windows.bat`
- **Mac:** double-click `start-mac.command` (if macOS blocks it: System Settings, Privacy & Security, Open Anyway)
- **Linux:** `python3 start.py`

It asks before installing anything. For your model, phone and voice, open this folder in an AI coding agent and paste:

> Read SETUP-WITH-AI.md and set up FixmyLife on my computer. Ask me before you download, install or switch anything on.

## What you need

- Linux (tested on one laptop). macOS and Windows have not been tried on a real computer yet
- [Obsidian](https://obsidian.md) to open your vault (recommended: this is how you read and edit your notes)
- Python 3, plus `python3-cryptography` for pings
- A model: any OpenAI-compatible server, on your computer or with your own API key
- For voice only: a local speech server on port 8101 with `/api/hear` (speech to text) and `/api/mp3` (read aloud). [Speech Pad](https://github.com/McGuffinworks/speech-pad) has both
- For the phone: an `https` address to your computer that only you can reach, such as a private VPN

## Start

1. Put your model in `loops/models.json`.
2. Copy `starter-vault/` somewhere private and fill in `Wiki/me.md`. That copy is your vault.
3. `python3 tools/fml_phone.py --vault "/path/to/your/vault"`
4. Open the link it prints. On an iPhone use the `https` address, then Share, then Add to Home Screen.

Try it with a made-up person first: `python3 demo/demo.py`

## Privacy and safety

- Your memos are **not** sent to a cloud model unless you switch that on. To use a cloud model, set
  `"allow_cloud_private": true` in `loops/models.json`. Your words then leave your computer.
- Pings work with no model at all.
- Pings travel through your phone maker's push service. The message is encrypted.
- The link holds a secret key. Do not share it. Never open port 8120 to the internet.
- It is **not** therapy or medical advice. In a crisis, contact a person or a local crisis line.

## Not done yet

- Pings do not repeat daily.
- Nothing records whether an experiment worked over weeks.
- No installer: an AI agent sets it up.

## Tests

`python3 -m unittest discover tests`

## Credit and licence

Created and designed by **McGuffin**, built with AI assistance. `FINGERPRINT.txt` lets the creator prove it.

Copyright © 2026 McGuffin. Licensed under the [GNU AGPL v3](LICENSE) or later. Additional term under section 7(b): copies and modified versions must keep the notice "Created by McGuffin" visible in the app.
