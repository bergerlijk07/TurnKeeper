#!/usr/bin/env python3
"""Package the extension as a .vsix without npm or vsce."""
import json
import sys
import zipfile
from pathlib import Path

here = Path(__file__).parent
publisher = sys.argv[1] if len(sys.argv) > 1 else "local"  # your Marketplace publisher ID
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
        "autoInstallHooks": boolean("Install the hooks when VS Code starts, if missing. This edits your user-level Claude Code, Codex and Copilot hook settings."),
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
    "name": "turnkeeper", "displayName": "TurnKeeper", "publisher": publisher,
    "repository": {"type": "git", "url": "https://github.com/bergerlijk07/TurnKeeper.git"},
    "categories": ["Other"], "keywords": ["claude", "codex", "copilot", "hooks", "usage", "handoff"], "version": "1.4.0",
    "description": "Turn limits, usage warnings and handoff files for Claude Code, Codex and Copilot",
    "engines": {"vscode": "^1.80.0"}, "main": "./extension.js",
    "activationEvents": ["onStartupFinished", "onUri"], "extensionKind": ["workspace"],
    "contributes": {
        "commands": [{"command": f"turnkeeper.{k}", "title": v, "category": "TurnKeeper"}
                     for k, v in commands.items()],
        "configuration": configuration,
    },
}

# The extension page shows these. LICENSE and icon.png are included once they exist.
assets = [("Microsoft.VisualStudio.Code.Manifest", "package.json"),
          ("Microsoft.VisualStudio.Services.Content.Details", "README.md"),
          ("Microsoft.VisualStudio.Services.Content.Changelog", "CHANGELOG.md")]
extras = ""
if (here / "LICENSE").exists():
    package["license"] = "SEE LICENSE IN LICENSE"
    assets.append(("Microsoft.VisualStudio.Services.Content.License", "LICENSE"))
    extras += "\n    <License>extension/LICENSE</License>"
if (here / "icon.png").exists():
    package["icon"] = "icon.png"
    assets.append(("Microsoft.VisualStudio.Services.Icons.Default", "icon.png"))
    extras += "\n    <Icon>extension/icon.png</Icon>"
(here / "package.json").write_text(json.dumps(package, indent=2) + "\n")
asset_lines = "".join(
    f'<Asset Type="{kind}" Path="extension/{name}" Addressable="true"/>' for kind, name in assets)

manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{package['name']}" Version="{package['version']}" Publisher="{package['publisher']}"/>
    <DisplayName>{package['displayName']}</DisplayName>
    <Description xml:space="preserve">{package['description']}</Description>{extras}
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{package['engines']['vscode']}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
    </Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets>{asset_lines}</Assets>
</PackageManifest>
"""
types = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
""" + "".join(f'<Default Extension="{e}" ContentType="{t}"/>' for e, t in [
    (".json", "application/json"), (".js", "application/javascript"), (".py", "text/plain"),
    (".md", "text/markdown"), (".png", "image/png"), (".vsixmanifest", "text/xml")]) + '<Override PartName="/extension/LICENSE" ContentType="text/plain"/>\n</Types>\n'

out = here / f"{package['name']}-{package['version']}.vsix"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("extension.vsixmanifest", manifest)
    z.writestr("[Content_Types].xml", types)
    for name in ["package.json", "extension.js", "dashboard.js", "charts.js", "coach.js", "org.js", "orgview.js", "turn_limit.py",
                 "README.md", "CHANGELOG.md", "LICENSE", "icon.png"]:
        if (here / name).exists():
            z.write(here / name, f"extension/{name}")
print("Built", out)
