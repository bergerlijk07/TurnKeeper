"""Run with: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "turn_limit.py"


class Hook(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        self.project = Path(temp.name).resolve() / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "TURN_NOTIFY": "0"}

    def config(self, **values):
        folder = self.home / ".turnkeeper"
        folder.mkdir(exist_ok=True)
        (folder / "config.json").write_text(json.dumps(values))

    def run_script(self, *args, payload=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=self.env, text=True,
                              input=json.dumps(payload) if payload else "", capture_output=True)

    def hook(self, event, sid="s1", **extra):
        payload = {"hook_event_name": event, "session_id": sid, "cwd": str(self.project), **extra}
        return self.run_script("--claude", payload=payload)

    def prompt(self, text, sid="s1", **extra):
        return self.hook("UserPromptSubmit", sid, prompt=text, **extra)

    def chat(self, sid="s1"):
        return json.loads((self.home / ".turnkeeper" / "sessions.json").read_text())[sid]

    def saved(self):
        return "".join(f.read_text() for f in (self.project / ".handoffs").iterdir())

    def test_last_turn_warning_then_block_with_handoff(self):
        self.config(limit=2, warnAt=15)
        self.assertEqual(self.prompt("add a login page").returncode, 0)
        self.assertIn("Last turn", self.prompt("style the login page").stdout)
        blocked = self.prompt("add a logout button")
        self.assertEqual(blocked.returncode, 2)
        self.assertEqual(self.chat()["blockReason"], "turns")
        self.assertEqual(self.chat()["turns"], 2)
        self.assertTrue(Path(self.chat()["handoff"]).exists())

    def test_blocked_message_links_to_a_new_chat(self):
        self.config(limit=1, continueLink="vscode://local.turnkeeper/continue")
        self.prompt("add a login page")
        self.assertIn("Continue in New Chat: vscode://local.turnkeeper/continue?session=s1\n",
                      self.prompt("add a logout button").stderr)

    def test_summary_requested_when_limit_is_below_warning(self):
        self.config(limit=1, warnAt=15)
        self.prompt("add a login page")
        self.assertIn('"block"', self.hook("Stop", last_assistant_message="done").stdout)

    def test_secrets_are_hidden(self):
        secrets = ["sk-ant-abcdefghijklmnopqrstuvwx", "hunter2hunter2", "s3cretpass"]
        self.prompt(f"use {secrets[0]} with password={secrets[1]} "
                    f"and postgres://admin:{secrets[2]}@db/x")
        self.hook("Stop", last_assistant_message=f"I used {secrets[0]}")
        for secret in secrets:
            self.assertNotIn(secret, self.saved())
        self.assertIn("[hidden]", self.saved())

    def test_ordinary_text_is_not_hidden(self):
        text = "raise the token limit: 500000 and explain the password reset flow"
        self.prompt(text)
        self.assertIn(text, self.saved())

    def test_prompt_saving_off(self):
        self.config(savePrompts=False)
        self.prompt("rename the zebra module")
        self.hook("Stop", last_assistant_message="renamed the zebra module")
        self.assertNotIn("zebra", self.saved())
        self.assertEqual(self.chat()["turns"], 1)

    def test_vague_prompt_stopped_once_and_not_counted(self):
        self.assertEqual(self.prompt("do the above").returncode, 2)
        self.assertEqual(self.prompt("do the above").returncode, 0)
        self.assertEqual(self.chat()["turns"], 1)
        for reply in ("do it", "yes", "continue"):
            self.assertEqual(self.prompt(reply).returncode, 0, reply)

    def test_budget_counts_each_reply_once(self):
        usage = {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 10000,
                 "cache_creation_input_tokens": 0}
        line = json.dumps({"type": "assistant", "message": {
            "id": "m1", "model": "claude-sonnet-5-6", "usage": usage}})
        transcript = self.home / "chat.jsonl"
        transcript.write_text(f"{line}\n{line}\nnot json\n")
        self.config(tokenLimit=12000)
        result = self.prompt("add a login page", transcript_path=str(transcript))
        self.assertEqual(result.returncode, 2)
        self.assertIn("budget", result.stderr)
        self.assertEqual(self.chat()["tokens"], 12000)
        self.assertAlmostEqual(self.chat()["cost"], 0.013)
        self.assertEqual(self.chat()["turns"], 0)

    def test_records_where_tokens_went(self):
        def reply(number, write, read):
            return json.dumps({"type": "assistant", "message": {
                "id": f"m{number}", "model": "claude-sonnet-5-6",
                "usage": {"cache_creation_input_tokens": write, "cache_read_input_tokens": read}}})

        result = json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": [{"type": "text", "text": "x" * 50000}]}]}})
        transcript = self.home / "chat.jsonl"
        transcript.write_text("\n".join([reply(1, 30000, 0), result, reply(2, 1000, 30000),
                                         reply(3, 40000, 0)]) + "\n")
        self.prompt("add a login page", transcript_path=str(transcript))
        detail = self.chat()["detail"]
        self.assertEqual((detail["rebuilds"], detail["bigResults"], detail["peak"]), (1, 1, 40000))
        self.assertAlmostEqual(detail["write"], .1775)
        self.assertEqual(detail["model"], "claude-sonnet-5-6")

    def test_new_topic_nudge(self):
        for text in ("build the login form", "validate the login form", "test the login form"):
            self.prompt(text)
        result = self.prompt("plan our summer holiday itinerary across Portugal including "
                             "trains, hostels, beaches, museums, restaurants")
        self.assertIn("new topic", result.stdout)

    def test_report_and_recommendation(self):
        self.assertIsNone(json.loads(self.run_script("--recommend").stdout)["limit"])
        for index in range(5):
            for turn in range(6):
                self.prompt(f"step {turn} still not working", sid=f"chat{index}")
        self.assertEqual(json.loads(self.run_script("--recommend").stdout)["limit"], 6)
        report = self.run_script("--report").stdout
        self.assertIn("| project | 5 | 30 |", report)
        self.assertIn("repeated", report)
        self.assertNotIn("step 1", report)


if __name__ == "__main__":
    unittest.main()
