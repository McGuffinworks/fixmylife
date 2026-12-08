#!/usr/bin/env python3
"""Pings to the phone (web push): one plan, one reminder, one smaller nudge 30 minutes later, then stop.

Uses the system's python3-cryptography. Messages are encrypted for the phone (RFC 8291) and signed (RFC 8292);
they travel through the phone maker's push service. Keys and the plan live in ~/.config/fml-phone/.
"""
import base64, datetime as dt, json, os, threading, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com")
CONTACT = "mailto:fixmylife@example.com"      # required by the standard; deliberately not a real address
NUDGE_AFTER = dt.timedelta(minutes=30)
TOO_LATE = dt.timedelta(hours=2)              # after this, say nothing instead of pinging out of the blue


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def b64d(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def point(key):
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def hkdf(salt, ikm, info, n):
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)


def encrypt(data, p256dh, auth, salt=None, private=None):
    """-> the body of one push message, readable only by the phone that gave p256dh and auth."""
    phone = b64d(p256dh)
    mine = ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP256R1()) if private \
        else ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    shared = mine.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), phone))
    mine_public = point(mine.public_key())
    ikm = hkdf(b64d(auth), shared, b"WebPush: info\0" + phone + mine_public, 32)
    key = hkdf(salt, ikm, b"Content-Encoding: aes128gcm\0", 16)
    nonce = hkdf(salt, ikm, b"Content-Encoding: nonce\0", 12)
    head = salt + (4096).to_bytes(4, "big") + bytes([len(mine_public)]) + mine_public
    return head + AESGCM(key).encrypt(nonce, data + b"\x02", None)


def http_post(url, body, headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers, method="POST"), timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


class Pings:
    def __init__(self, folder, post=http_post):
        self.dir, self.post, self.lock = Path(folder), post, threading.RLock()
        self.dir.mkdir(parents=True, exist_ok=True)

    # --- files ---
    def _read(self, name, empty):
        try:
            return json.loads((self.dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty

    def _write(self, name, data):
        tmp = self.dir / (name + ".new")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.dir / name)

    def private_key(self):
        with self.lock:
            f = self.dir / "vapid.pem"
            if not f.exists():
                pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                os.write(fd, pem)
                os.close(fd)
            return serialization.load_pem_private_key(f.read_bytes(), None)

    def public_key(self):
        return b64(point(self.private_key().public_key()))

    def auth_header(self, endpoint):
        u = urlparse(endpoint)
        claims = {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": CONTACT}
        signed = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode()) + "." + b64(json.dumps(claims).encode())
        r, s = utils.decode_dss_signature(self.private_key().sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
        return f"vapid t={signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={self.public_key()}"

    # --- the phone ---
    def subs(self):
        return self._read("subs.json", [])

    def subscribe(self, sub):
        u = urlparse(str(sub.get("endpoint", "")))
        host = u.hostname or ""
        if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in PUSH_HOSTS):
            raise ValueError("not a phone push address")
        keys = sub.get("keys") or {}
        if len(b64d(str(keys.get("p256dh", "")))) != 65 or len(b64d(str(keys.get("auth", "")))) != 16:
            raise ValueError("the phone sent bad keys")
        with self.lock:
            rest = [s for s in self.subs() if s["endpoint"] != sub["endpoint"]]
            self._write("subs.json", (rest + [{"endpoint": sub["endpoint"], "keys": keys}])[-5:])

    def send(self, title, body):
        """-> how many phones accepted it."""
        data = json.dumps({"title": title, "body": body[:600]}, ensure_ascii=False).encode("utf-8")
        ok, dead = 0, []
        for s in self.subs():
            headers = {"TTL": "3600", "Urgency": "high", "Content-Encoding": "aes128gcm",
                       "Content-Type": "application/octet-stream", "Authorization": self.auth_header(s["endpoint"])}
            try:
                code = self.post(s["endpoint"], encrypt(data, s["keys"]["p256dh"], s["keys"]["auth"]), headers)
            except OSError:
                continue
            if code in (200, 201, 202):
                ok += 1
            elif code in (404, 410):
                dead.append(s["endpoint"])
        if dead:
            with self.lock:
                self._write("subs.json", [s for s in self.subs() if s["endpoint"] not in dead])
        return ok

    # --- the plan ---
    def plan(self):
        return self._read("plan.json", None)

    def set_plan(self, text, at, now=None):
        """at is HH:MM; a time already past means tomorrow."""
        text = text.strip()[:300]
        if not text:
            raise ValueError("write your one thing first")
        now = now or dt.datetime.now().astimezone()
        try:
            h, m = (int(x) for x in at.split(":")[:2])
            when = now.replace(hour=h, minute=m, second=0, microsecond=0)
        except (ValueError, AttributeError):
            raise ValueError("pick a time")
        if when <= now:
            when += dt.timedelta(days=1)
        plan = {"text": text, "at": when.isoformat(), "state": "waiting"}
        with self.lock:
            self._write("plan.json", plan)
        return plan

    def tick(self, now=None):
        now = now or dt.datetime.now().astimezone()
        with self.lock:
            p = self.plan()
            if not p or p["state"] not in ("waiting", "pinged"):
                return
            if p["state"] == "waiting":
                due = dt.datetime.fromisoformat(p["at"])
                if now < due:
                    return
                if now - due > TOO_LATE:
                    p["state"] = "missed"
                elif self.send("Your one thing", p["text"]):
                    p.update(state="pinged", pinged=now.isoformat())
                else:
                    return                          # nothing got through: try again next tick
            else:
                since = now - dt.datetime.fromisoformat(p["pinged"])
                if since < NUDGE_AFTER:
                    return
                if since <= TOO_LATE:
                    self.send("Smaller is fine", "Just 2 minutes of: " + p["text"])
                p["state"] = "nudged"
            self._write("plan.json", p)

    def answer(self, done):
        with self.lock:
            p = self.plan()
            if not p or p["state"] in ("done", "not yet"):
                raise ValueError("there is no open plan")
            p["state"] = "done" if done else "not yet"
            self._write("plan.json", p)
            return p

    def run_forever(self, every=20):
        while True:
            try:
                self.tick()
            except Exception as e:                  # a bad network must not kill the reminder loop
                print(f"ping: {e}")
            time.sleep(every)
