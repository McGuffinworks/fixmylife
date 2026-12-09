"""Pings: one plan, one reminder, one smaller nudge, then stop. No real push service is called."""
import os
import base64, datetime as dt, importlib.util, json, tempfile, unittest
from pathlib import Path

sp = importlib.util.spec_from_file_location("fml_ping", Path(__file__).resolve().parent.parent / "tools/fml_ping.py")
P = importlib.util.module_from_spec(sp)
sp.loader.exec_module(P)
b = P.b64d
SUB = {"endpoint": "https://web.push.apple.com/abc",
       "keys": {"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                "auth": "BTBZMqHH6r4Tts7J_aSIgg"}}


class Encryption(unittest.TestCase):
    def test_the_official_example_rfc8291(self):
        body = P.encrypt(b"When I grow up, I want to be a watermelon", SUB["keys"]["p256dh"], SUB["keys"]["auth"],
                         salt=b("DGv6ra1nlYgDCS1FRnbzlw"), private=b("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"))
        self.assertEqual(P.b64(body),
                         "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
                         "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    def test_signature_is_valid_and_carries_no_personal_address(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils
        pings = P.Pings(Path(tempfile.mkdtemp()))
        head = pings.auth_header(SUB["endpoint"])
        jwt, key = head.split("t=")[1].split(", k=")
        h, c, s = jwt.split(".")
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b(key))
        sig = b(s)
        pub.verify(utils.encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")),
                   f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))
        claims = json.loads(b(c))
        self.assertEqual(claims["aud"], "https://web.push.apple.com")
        self.assertEqual(claims["sub"], "mailto:fixmylife@example.com")
        if os.name != "nt":                    # Windows has no owner-only file mode
            self.assertEqual(oct((pings.dir / "vapid.pem").stat().st_mode & 0o777), "0o600")


class Plan(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.pings = P.Pings(Path(tempfile.mkdtemp()), post=lambda url, body, headers: (self.sent.append(url), 201)[1])
        self.pings.subscribe(SUB)
        self.t = dt.datetime(2026, 12, 8, 9, 0).astimezone()

    def later(self, minutes):
        return self.t + dt.timedelta(minutes=minutes)

    def test_pings_at_the_time_once_then_one_smaller_nudge_then_stops(self):
        self.pings.set_plan("open the book", "09:10", now=self.t)
        for minute, total in ((5, 0), (10, 1), (11, 1), (39, 1), (40, 2), (200, 2)):
            self.pings.tick(self.later(minute))
            self.assertEqual(len(self.sent), total, minute)

    def test_answering_stops_the_nudge(self):
        self.pings.set_plan("open the book", "09:10", now=self.t)
        self.pings.tick(self.later(10))
        done = self.pings.answer(True)
        self.assertEqual(done["state"], "done")
        self.pings.tick(self.later(60))
        self.assertEqual(len(self.sent), 1)

    def test_a_time_already_past_means_tomorrow(self):
        plan = self.pings.set_plan("stretch", "08:00", now=self.t)
        self.assertEqual(plan["at"][:16], "2026-12-09T08:00")

    def test_a_nudge_is_not_fired_hours_late(self):
        self.pings.set_plan("stretch", "09:10", now=self.t)
        self.pings.tick(self.later(10 + 5 * 60))          # laptop was asleep
        self.assertEqual((len(self.sent), self.pings.plan()["state"]), (0, "missed"))

    def test_only_real_push_services_are_accepted(self):
        for bad in ("http://web.push.apple.com/x", "https://127.0.0.1/x", "https://push.apple.com.evil.test/x"):
            with self.assertRaises(ValueError):
                self.pings.subscribe({"endpoint": bad, "keys": SUB["keys"]})

    def test_a_dead_phone_address_is_forgotten(self):
        self.pings.post = lambda *a: 410
        self.assertEqual(self.pings.send("t", "b"), 0)
        self.assertEqual(self.pings.subs(), [])


if __name__ == "__main__":
    unittest.main()
