#!/usr/bin/env python3
"""Write package.json, then package the extension with vsce (needs Node 22)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

here = Path(__file__).parent
publisher = "bergerlijk07"  # the Marketplace publisher ID
VSCE = "@vscode/vsce@4.1.1"
def number(default, text):
    return {"type": "integer", "minimum": 0, "default": default, "scope": "application",
            "markdownDescription": text}


def boolean(text, default=True):
    return {"type": "boolean", "default": default, "scope": "application", "markdownDescription": text}


amount = {"type": "number", "minimum": 0, "default": 0, "scope": "application",
          "markdownDescription": "Stop a chat once its estimated cost reaches this many US dollars. `0` (default) is off. Claude Code only."}

# The Settings page shows these groups, and the settings in them, in this order.
groups = {
    "General": {
        "enabled": boolean("Turn all TurnKeeper checks on or off."),
        "autoInstallHooks": boolean("Put the hooks back when VS Code starts, if missing. Turned on when you agree to install them. This edits your user-level Claude Code, Codex and Copilot hook settings.", False),
    },
    "1. Chat length": {
        "limit": number(25, "**Most turns in one chat.** The next prompt is blocked. Default `25`; `0` is no limit. Claude, Codex and Copilot publish no per-chat turn limit, so this is your own choice."),
        "warnAt": number(15, "**Warn at this turn** and write a handoff summary. Keep it below the limit. Default `15`; `0` is off."),
        "compactReset": boolean("Start the turn count again when a chat is compacted. Claude Code and Codex.", False),
        "projectLimits": {"type": "object", "default": {}, "scope": "application",
                          "markdownDescription": "Limits for particular folders, such as `{\"/path/to/project\": {\"limit\": 40, \"warnAt\": 30}}`. Also `tokenLimit` and `costLimit`. Or run **TurnKeeper: Set Limits for This Project**.",
                          "additionalProperties": {"type": "object", "properties": {
                              key: {"type": "number", "minimum": 0} for key in ("limit", "warnAt", "tokenLimit", "costLimit")}}},
    },
    "2. Context and cache": {
        "contextWarn": number(150000, "Suggest `/compact` or a new chat once a Claude Code or Codex chat's context reaches this many tokens. Default `150000`; `0` is off."),
        "autoCompact": number(0, "Make Claude Code and Codex compact a chat automatically near this many context tokens, with a warning at 80%. At least `100000`; `150000` is a sensible value. `0` (default) is off. A value you set yourself is left alone."),
        "cacheWarn": boolean("After a long break, stop a prompt once if the cache has expired and the context is large. Send it again to go ahead. Claude Code only."),
    },
    "3. Handoff and output": {
        "autoHandoff": boolean("Start a new chat with the last handoff summary of this project, if it is under a day old. Claude Code and Codex."),
        "compactGuide": boolean("Ask `/compact` to keep the goal, decisions, changed files and next steps. Claude Code only."),
        "handoffDays": number(90, "Delete handoff files that TurnKeeper wrote once they are this many days old. Your own files are left alone. Default `90`; `0` keeps them all."),
        "trimOutput": number(0, "Shorten Bash output longer than this many characters before Claude reads it. A copy is saved in `.handoffs/output`. `12000` is a sensible value; `0` (default) is off. Claude Code only."),
    },
    "4. Chat budget": {
        "tokenLimit": number(0, "Stop a chat once it has used this many tokens, counting cached input, so long chats reach millions. `0` (default) is off. Claude Code and Codex."),
        "costLimit": amount,
    },
    "5. Usage warnings (these never block)": {
        "monthlyBudget": {**amount, "markdownDescription": "Warn at 80% and 100% of this many US dollars in a calendar month, Claude Code and Copilot together; Codex cost is not estimated. `0` (default) is off."},
        "dailyWarn": number(50, "Warn at this many turns in one day, across all chats. Default `50`; `0` is off."),
        "totalWarn": number(500, "Warn at this many turns in total. Default `500`; `0` is off."),
        "notifications": boolean("Show macOS pop-ups for these warnings."),
    },
    "6. Tips and privacy": {
        "topicNudge": boolean("Suggest a new chat when a prompt looks unrelated to the chat so far."),
        "promptCoach": boolean("Stop a vague prompt such as 'do the above' once, without counting it."),
        "toolLog": boolean("List each tool call on the dashboard. What a call worked on, such as a file or command, is kept only while **Save Prompts** is on."),
        "savePrompts": boolean("Keep prompts and replies in handoff files. Off also turns off the new-topic and going-in-circles checks."),
    },
}
configuration = [
    {"title": title, "order": index,
     "properties": {f"turnkeeper.{key}": {**value, "order": position}
                    for position, (key, value) in enumerate(entries.items())}}
    for index, (title, entries) in enumerate(groups.items())
]
commands = {"install": "Install Hooks", "uninstall": "Remove Hooks", "showUsage": "Show Usage",
            "dashboard": "Dashboard",
            "openHandoff": "Open Latest Handoff", "continueChat": "Continue in New Chat",
            "weeklyReport": "Weekly Report", "recommendLimit": "Suggest a Turn Limit",
            "openSettings": "Open Settings", "organization": "Organization Usage",
            "connectOrg": "Connect Organization", "disconnectOrg": "Disconnect Organization", "handoffNow": "Hand Off Now",
            "continueFrom": "Continue from a Past Handoff", "checkSetup": "Check Setup",
            "projectLimits": "Set Limits for This Project"}
package = {
    "name": "turnkeeper-ai", "displayName": "TurnKeeper AI", "publisher": publisher,
    "repository": {"type": "git", "url": "https://github.com/bergerlijk07/TurnKeeper.git"},
    "categories": ["Other"], "keywords": ["claude", "codex", "copilot", "hooks", "usage", "handoff"], "version": "1.1.0",
    "description": "Turn limits, usage warnings and handoff files for Claude Code, Codex and Copilot",
    "engines": {"vscode": "^1.80.0"}, "main": "./extension.js",
    "activationEvents": ["onStartupFinished", "onUri"], "extensionKind": ["workspace"],
    "license": "MIT", "icon": "icon.png",
    # Runs under plain Node once the extension is uninstalled and VS Code is restarted.
    "scripts": {"vscode:uninstall": "node ./uninstall.js"},
    "contributes": {
        "commands": [{"command": f"turnkeeper.{k}", "title": v, "category": "TurnKeeper"}
                     for k, v in commands.items()],
        "configuration": configuration,
    },
}

(here / "package.json").write_text(json.dumps(package, indent=2) + "\n")

npx = shutil.which("npx")  # npx.cmd on Windows
if not npx:
    sys.exit("npx was not found. Install Node 22 to build the package.")
# .vscodeignore lists the only files that go in.
sys.exit(subprocess.run([npx, "--yes", VSCE, "package", "--no-dependencies"], cwd=here).returncode)
