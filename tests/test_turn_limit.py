"""Run with: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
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
        self.env = {"HOME": str(self.home), "USERPROFILE": str(self.home), "PATH": os.environ["PATH"],
                    "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "PYTHONUTF8": "1",
                    "TURN_NOTIFY": "0"}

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

    def transcript(self, context, minutes_ago, hour=False):
        stamp = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        usage = {"cache_creation_input_tokens": context}
        if hour:
            usage["cache_creation"] = {"ephemeral_1h_input_tokens": context}
        path = self.home / "chat.jsonl"
        path.write_text(json.dumps({"type": "assistant", "timestamp": stamp.isoformat(), "message": {
            "id": "m1", "model": "claude-sonnet-5-6", "usage": usage,
            "content": [{"type": "tool_use", "id": "t1", "name": "Read"}]}}) + "\n")
        return str(path)

    def test_large_context_warns_once(self):
        path = self.transcript(160000, minutes_ago=0)
        self.assertIn("/compact", self.prompt("add a login page", transcript_path=path).stdout)
        self.assertNotIn("/compact", self.prompt("style the header", transcript_path=path).stdout)
        detail = self.chat()["detail"]
        self.assertEqual((detail["timeline"], detail["tools"]), ([160000], {"Read": 1}))
        self.assertEqual(sum(day[0] for day in detail["days"].values()), 160000)

    def test_context_warning_off_or_under(self):
        path = self.transcript(100000, minutes_ago=0)
        self.assertNotIn("/compact", self.prompt("add a login page", transcript_path=path).stdout)
        self.config(contextWarn=0)
        path = self.transcript(900000, minutes_ago=0)
        self.assertNotIn("/compact", self.prompt("style the header", transcript_path=path).stdout)

    def test_cold_cache_stops_one_prompt(self):
        path = self.transcript(80000, minutes_ago=10)
        stopped = self.prompt("add a login page", transcript_path=path)
        self.assertEqual(stopped.returncode, 2)
        self.assertIn("about $0.20", stopped.stderr)
        self.assertEqual(self.prompt("add a login page", transcript_path=path).returncode, 0)
        self.assertEqual(self.chat()["turns"], 1)

    def test_cold_cache_respects_lifetime_size_commands_and_setting(self):
        warm = self.transcript(80000, minutes_ago=30, hour=True)
        self.assertEqual(self.prompt("add a login page", transcript_path=warm).returncode, 0)
        small = self.transcript(10000, minutes_ago=600)
        self.assertEqual(self.prompt("style the header", transcript_path=small).returncode, 0)
        cold = self.transcript(80000, minutes_ago=600)
        self.assertEqual(self.prompt("/review", transcript_path=cold).returncode, 0)
        self.hook("PreCompact", transcript_path=cold)
        self.assertEqual(self.prompt("write the tests", transcript_path=cold).returncode, 0)
        self.config(cacheWarn=False)
        other = self.transcript(80000, minutes_ago=600)
        self.assertEqual(self.prompt("fix the footer", "s2", transcript_path=other).returncode, 0)

    def test_imports_past_chats_once(self):
        folder = self.home / ".claude" / "projects" / "p"
        folder.mkdir(parents=True)
        stamp = datetime.now(timezone.utc).isoformat()

        def line(kind, **message):
            return json.dumps({"type": kind, "timestamp": stamp, "cwd": "/x/demo", "message": message})

        (folder / "old.jsonl").write_text("\n".join([
            line("user", content="secret plan"),
            line("assistant", id="m1", model="claude-sonnet-5-6", usage={"output_tokens": 100}),
            line("user", content=[{"type": "tool_result", "content": "ok"}])]) + "\n")
        self.config(dailyWarn=1)
        for _ in range(2):
            self.assertEqual(self.run_script("--import").returncode, 0)
        usage = json.loads((self.home / ".turnkeeper" / "usage.json").read_text())
        self.assertEqual([day["claude"] for day in usage["imported"].values()], [1])
        self.assertEqual((usage["total"], usage["days"]), (0, {}))
        self.assertEqual((self.chat("old")["turns"], self.chat("old")["tokens"]), (1, 100))
        self.assertNotIn("secret", (self.home / ".turnkeeper" / "sessions.json").read_text())

    def test_imports_past_copilot_chats_once(self):
        base = {"darwin": "Library/Application Support", "win32": "AppData/Roaming"}
        user = self.home / base.get(sys.platform, ".config") / "Code" / "User"
        workspace = user / "workspaceStorage" / "abc"
        empty = user / "globalStorage" / "emptyWindowChatSessions"
        (workspace / "chatSessions").mkdir(parents=True)
        empty.mkdir(parents=True)
        (workspace / "workspace.json").write_text(json.dumps({"folder": "file:///x/my%20demo"}))
        now = int(datetime.now().timestamp() * 1000)

        def request(text, stamp=now):
            return {"timestamp": stamp, "message": {"text": text}}

        (workspace / "chatSessions" / "new.jsonl").write_text("\n".join(json.dumps(line) for line in [
            {"kind": 0, "v": {"requests": [request("secret plan")]}},
            {"kind": 2, "k": ["requests"], "v": [request("undone")]},
            {"kind": 2, "k": ["requests"], "i": 1, "v": [request("redone"), request("[turn-limit] x")]},
            {"kind": 1, "k": ["requests", 0, "result"], "v": {}}]) + "\nnot json\n")
        (empty / "older.json").write_text(json.dumps({"requests": [request("hello")]}))
        (empty / "blank.json").write_text(json.dumps({"requests": []}))
        (empty / "stale.json").write_text(json.dumps({"requests": [request("hi", 1000)]}))
        for _ in range(2):
            self.assertEqual(self.run_script("--import").returncode, 0)
        usage = json.loads((self.home / ".turnkeeper" / "usage.json").read_text())
        self.assertEqual([day["copilot"] for day in usage["imported"].values()], [3])
        self.assertEqual((usage["total"], usage["days"]), (0, {}))
        self.assertEqual((self.chat("new")["turns"], self.chat("new")["tool"],
                          self.chat("new")["project"]), (2, "copilot", "/x/my demo"))
        self.assertEqual(self.chat("older")["project"], "No folder")
        saved = (self.home / ".turnkeeper" / "sessions.json").read_text()
        for absent in ("secret", "blank", "stale"):
            self.assertNotIn(absent, saved)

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
