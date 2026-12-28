#!/usr/bin/env python3
"""Count turns per agent session, warn, limit, and write a handoff document.

Works from hook JSON on stdin (Claude Code and GitHub Copilot in VS Code).
Settings (environment variables): TURN_WARN (15), TURN_LIMIT (25),
TURN_DAILY_WARN (50), TURN_TOTAL_WARN (500), TURN_NOTIFY (1, macOS pop-ups).
Install for all projects:  python3 turn_limit.py --install
Remove the hooks:          python3 turn_limit.py --uninstall
Show usage counts:         python3 turn_limit.py --usage
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

CONFIG = Path.home() / ".turnkeeper" / "config.json"  # written by the VS Code extension


def load_config():
    try:
        data = json.loads(CONFIG.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


SETTINGS = load_config()


def number(env, key, default):
    """Environment variable first, then the config file. 0 turns a check off."""
    for value in (os.environ.get(env), SETTINGS.get(key)):
        try:
            return int(value)
        except (TypeError, ValueError):
            pass
    return default


WARN = number("TURN_WARN", "warnAt", 15)
LIMIT = number("TURN_LIMIT", "limit", 25)
MARK = "[turn-limit]"  # tags the prompt this hook itself generates
DAILY_WARN = number("TURN_DAILY_WARN", "dailyWarn", 50)
TOTAL_WARN = number("TURN_TOTAL_WARN", "totalWarn", 500)
USAGE = Path.home() / ".turnkeeper" / "usage.json"  # shared by all projects


def read_usage():
    try:
        return json.loads(USAGE.read_text())
    except FileNotFoundError:
        return {"total": 0, "days": {}}


def add_usage(tool):
    """Add one turn and return (today's count, all-time count)."""
    USAGE.parent.mkdir(exist_ok=True)
    with open(USAGE.with_suffix(".lock"), "w") as lock:
        try:
            import fcntl  # not on Windows
            fcntl.flock(lock, fcntl.LOCK_EX)
        except ImportError:
            pass
        usage = read_usage()
        day = usage["days"].setdefault(f"{datetime.now():%Y-%m-%d}", {})
        day[tool] = day.get(tool, 0) + 1
        usage["total"] += 1
        tmp = USAGE.with_suffix(".tmp")
        tmp.write_text(json.dumps(usage, indent=2))
        tmp.replace(USAGE)
    return sum(day.values()), usage["total"]


def notify(text):
    wanted = SETTINGS.get("notifications", True) and os.environ.get("TURN_NOTIFY", "1") == "1"
    if sys.platform == "darwin" and wanted:
        try:
            subprocess.run(["osascript", "-e",
                            f'display notification "{text}" with title "TurnKeeper"'],
                           capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def check_usage(tool):
    """Return warning text, with a pop-up at the threshold and every 10 turns after."""
    try:
        today, total = add_usage(tool)
    except (OSError, ValueError, KeyError) as exc:
        return f"Usage count unavailable: {exc}"
    warnings = []
    for label, count, limit in (("today", today, DAILY_WARN), ("in total", total, TOTAL_WARN)):
        if limit > 0 and count >= limit:
            text = f"{count} turns {label} (warning level {limit})."
            warnings.append(text)
            if (count - limit) % 10 == 0:
                notify(text)
    return " ".join(warnings)


def show_usage():
    usage = read_usage()
    for date, tools in sorted(usage["days"].items())[-14:]:
        detail = ", ".join(f"{k} {v}" for k, v in sorted(tools.items()))
        print(f"{date}: {sum(tools.values())} ({detail})")
    print(f"Total: {usage['total']}")


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", str(root), *args],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.rstrip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def write_handoff(root, doc, summary, state, sid):
    text = summary.read_text(errors="replace").strip() if summary.exists() else ""
    prompts = "\n".join(f"{i}. {p}" for i, p in enumerate(state["prompts"], 1))
    parts = [
        "# Session handoff",
        f"Session `{sid}` · {state['turns']} turns · {datetime.now():%Y-%m-%d %H:%M}",
        "## Summary", text or "_Not written yet by the agent._",
        "## Prompts in this session", prompts or "_None recorded._",
        "## Last agent reply", state.get("last_reply") or "_Not provided by this tool._",
        "## Uncommitted changes", "```\n" + (git(root, "status", "--short") or "none") + "\n```",
        "## Recent commits", "```\n" + (git(root, "log", "--oneline", "-5") or "none") + "\n```",
    ]
    doc.write_text("\n\n".join(parts) + "\n")


# Current install path, then the one used before the rename.
OURS = (".turnkeeper/turn_limit.py", ".agent-turns/turn_limit.py")


def setup(install):
    home = Path.home()
    script = home / ".turnkeeper" / "turn_limit.py"
    command = 'python3 "$HOME/.turnkeeper/turn_limit.py"'
    claude = home / ".claude" / "settings.json"
    copilot = home / ".copilot" / "hooks" / "turnkeeper.json"
    # Invalid JSON raises here, before anything is changed.
    settings = json.loads(claude.read_text()) if claude.exists() else {}
    before = json.dumps(settings, sort_keys=True)
    (home / ".copilot" / "hooks" / "turn-limit.json").unlink(missing_ok=True)  # old name
    old_usage = home / ".agent-turns" / "usage.json"
    if old_usage.exists() and not USAGE.exists():
        USAGE.parent.mkdir(exist_ok=True)
        USAGE.write_text(old_usage.read_text())

    hooks = settings.setdefault("hooks", {})
    for event in ["UserPromptSubmit", "Stop", "PreCompact"]:
        groups = []
        for group in hooks.get(event, []):
            others = [h for h in group.get("hooks", [])
                      if not any(m in h.get("command", "") for m in OURS)]
            if others:
                groups.append({**group, "hooks": others})
        if install:
            groups.append({"hooks": [{"type": "command", "command": command + " --claude"}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if not hooks:
        settings.pop("hooks")

    if install:
        script.parent.mkdir(exist_ok=True)
        if Path(__file__).resolve() != script.resolve():
            script.write_text(Path(__file__).read_text())
        copilot.parent.mkdir(parents=True, exist_ok=True)
        entries = {e: [{"type": "command", "command": command}]
                   for e in ["UserPromptSubmit", "PreToolUse", "Stop", "PreCompact"]}
        copilot.write_text(json.dumps({"version": 1, "hooks": entries}, indent=2) + "\n")
    else:
        copilot.unlink(missing_ok=True)

    if json.dumps(settings, sort_keys=True) != before:
        claude.parent.mkdir(exist_ok=True)
        if claude.exists():
            backup = claude.with_name(f"settings.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
            backup.write_text(claude.read_text())
            print("Backed up Claude settings to", backup)
        claude.write_text(json.dumps(settings, indent=2) + "\n")
    print("Installed for all projects." if install else
          "Hooks removed. Script and usage counts are still in ~/.turnkeeper.")


def main():
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        setup("--install" in sys.argv)
        return 0
    if "--usage" in sys.argv:
        show_usage()
        return 0
    data = json.load(sys.stdin)
    if SETTINGS.get("enabled", True) is False:
        return 0
    event = data.get("hook_event_name", "")
    # Copilot also reads .claude/settings.json. Its payload has a timestamp,
    # so skip the Claude copy there to avoid counting every turn twice.
    if "--claude" in sys.argv and "timestamp" in data:
        return 0

    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id", ""))) or "unknown"
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
    root = Path(git(cwd, "rev-parse", "--show-toplevel") or cwd)
    folder = root / ".handoffs"
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n")  # prompts stay out of git

    state_file = folder / f"{sid}.json"
    doc = folder / f"handoff-{sid}.md"
    summary = folder / f"summary-{sid}.md"
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {"turns": 0, "prompts": [], "asked": False, "last_reply": ""}

    code, out = 0, {}
    if event == "UserPromptSubmit":
        prompt = str(data.get("prompt", ""))
        if not prompt.startswith(MARK):
            state["turns"] += 1
            over = 0 < LIMIT < state["turns"]
            label = "(over limit) " if over else ""
            state["prompts"].append(label + " ".join(prompt.split())[:300])
            if over:
                print(f"Turn limit of {LIMIT} reached. Start a new session and "
                      f"attach {doc}", file=sys.stderr)
                code = 2
            else:
                messages = []
                if 0 < WARN <= state["turns"]:
                    messages.append(f"Turn {state['turns']} of {LIMIT or 'no limit'}. Handoff file: {doc}")
                messages.append(check_usage("claude" if "--claude" in sys.argv else "copilot"))
                text = " ".join(m for m in messages if m)
                if text:
                    out = {"systemMessage": text}
    elif event == "PreToolUse":
        if 0 < LIMIT < state["turns"]:
            reason = f"Turn limit of {LIMIT} reached. Tell the user to start a new session."
            out = {"permissionDecision": "deny", "permissionDecisionReason": reason,
                   "hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": reason}}
    elif event == "Stop":
        state["last_reply"] = str(data.get("last_assistant_message") or "")[:3000]
        if 0 < WARN <= state["turns"] and not state["asked"] and not data.get("stop_hook_active"):
            state["asked"] = True
            reason = (f"{MARK} This session is at turn {state['turns']} of {LIMIT or 'no limit'}. "
                      f"Write a handoff summary to {summary} with these headings: Goal, "
                      "Done, Decisions and why, Open problems, Next steps, Key files. "
                      "Then tell the user to start a new session soon.")
            out = {"decision": "block", "reason": reason}

    state_file.write_text(json.dumps(state))
    if 0 < WARN <= state["turns"] or event == "PreCompact":
        write_handoff(root, doc, summary, state, sid)
    if out:
        print(json.dumps(out))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # a broken hook must not lock you out
        print(f"turn_limit hook error: {exc}", file=sys.stderr)
        sys.exit(1)
