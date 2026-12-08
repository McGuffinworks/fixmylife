"""Long-term memory: a handoff note the model rewrites, checked by a plain program before it is kept."""
import contextlib, importlib.util, io, json, tempfile, unittest
from pathlib import Path

sp = importlib.util.spec_from_file_location("fml", Path(__file__).resolve().parent.parent / "tools/fml.py")
F = importlib.util.module_from_spec(sp)
sp.loader.exec_module(F)

GOOD = """## What I want
- learn to juggle (2026-12-01)
## What I tried
- nothing yet
## What works
- nothing yet
## What does not work
- nothing yet
## Open questions
- nothing yet"""


class Memory(unittest.TestCase):
    def setUp(self):
        self.v = Path(tempfile.mkdtemp())
        (self.v / "Inbox").mkdir()
        self.models = self.v / "models.json"
        self.models.write_text(json.dumps({"models": [{"name": "fake", "where": "local", "kind": "openai", "base_url": "x", "model": "x"}]}))
        self.asked, self.answer = [], GOOD
        F.ask = lambda m, s, p: (self.asked.append(p), self.answer)[1]
        self.mem = self.v / "AI/memory/MEMORY.md"

    def memo(self, name, text):
        (self.v / "Inbox" / name).write_text(f"---\ntype: memo\n---\n\n{text}\n")

    def run_loop(self, loop="memory", *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            F.main(["--vault", str(self.v), "--models", str(self.models), "run", loop, "--model", "fake", *extra])
        return out.getvalue()

    def test_what_you_said_gets_written_down(self):
        self.memo("2026-12-01-100000 memo.md", "I want to learn to juggle")
        self.run_loop()
        self.assertIn("learn to juggle", self.mem.read_text())
        self.assertIn("I want to learn to juggle", self.asked[0])
        self.assertTrue((self.v / "AI/memory/RULES.md").exists())

    def test_only_new_notes_and_old_version_kept(self):
        self.memo("2026-12-01-100000 memo.md", "FIRST")
        self.run_loop()
        self.assertIn("Nothing new", self.run_loop())
        self.assertEqual(len(self.asked), 1)
        self.memo("2026-12-02-100000 memo.md", "SECOND")
        self.run_loop()
        self.assertIn("SECOND", self.asked[1])
        self.assertNotIn("FIRST", self.asked[1])
        self.assertEqual(len(list((self.v / "AI/memory/history").glob("*.md"))), 1)

    def test_bad_memory_is_refused(self):
        self.memo("2026-12-01-100000 memo.md", "hello")
        self.run_loop()
        before = self.mem.read_text()
        self.memo("2026-12-02-100000 memo.md", "again")
        self.answer = GOOD.replace("2026-12-01", "2020-01-01")       # a day you never wrote anything
        with self.assertRaises(SystemExit):
            self.run_loop()
        self.assertEqual(self.mem.read_text(), before)
        self.answer = GOOD
        self.run_loop()                                              # the note is still unread, so it is retried
        self.assertIn("again", self.asked[-1])

    def test_check(self):
        days = ["2026-12-01"]
        self.assertEqual(F.check_memory(GOOD, "", days), [])
        self.assertTrue(F.check_memory("## What I want\n- x (2026-12-01)", "", days))
        self.assertTrue(F.check_memory(GOOD.replace(" (2026-12-01)", ""), "", days))
        self.assertTrue(F.check_memory(GOOD + "\n- " + "word " * 700 + "(2026-12-01)", "", days))
        old = "\n".join(f"- thing {i} (2026-12-01)" for i in range(8))
        self.assertTrue(F.check_memory(GOOD, old, days))             # 8 lines shrank to 1

    def test_one_page_shows_what_you_said_and_what_it_answered(self):
        self.memo("2026-12-01-100000 memo.md", "OLDER words")
        self.memo("2026-12-02-100000 memo.md", "NEWER words")
        (self.v / "AI/replies").mkdir(parents=True)
        (self.v / "AI/replies/2026-12-01-100005 reply.md").write_text("---\nloop: reply\n---\nANSWER one\n")
        said = F.said(self.v)
        self.assertEqual([x["text"] for x in said], ["NEWER words", "OLDER words"])
        self.assertEqual([x["answer"] for x in said], ["", "ANSWER one"])
        self.answer = "ok"
        self.run_loop("reply", "--text", "hi")
        page = (self.v / "AI/My memory.md").read_text()
        self.assertIn("![[AI/memory/MEMORY]]", page)
        self.assertLess(page.index("NEWER words"), page.index("OLDER words"))

    def test_answers_read_the_memory(self):
        self.memo("2026-12-01-100000 memo.md", "I want to learn to juggle")
        self.run_loop()
        self.answer = "ok"
        self.run_loop("reply", "--text", "what do I want?")
        self.assertIn("learn to juggle", self.asked[-1])


if __name__ == "__main__":
    unittest.main()
