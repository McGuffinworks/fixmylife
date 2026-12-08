import json, unittest
from pathlib import Path

MODELS = json.loads((Path(__file__).resolve().parent.parent / "loops/models.json").read_text(encoding="utf-8"))["models"]


class CloudCallHasNoHands(unittest.TestCase):
    def test_claude_gets_no_tools(self):
        """The app feeds spoken words and video transcripts to this command. It may answer, never act."""
        for m in MODELS:
            if m["kind"] == "cli" and m["command"][0] == "claude":
                cmd = m["command"]
                self.assertIn("--tools", cmd, m["name"])
                self.assertEqual(cmd[cmd.index("--tools") + 1], "", m["name"])
                self.assertIn("--strict-mcp-config", cmd, m["name"])
                self.assertIn("--safe-mode", cmd, m["name"])


if __name__ == "__main__":
    unittest.main()
