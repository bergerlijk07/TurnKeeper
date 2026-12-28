#!/usr/bin/env python3
"""Package the extension as a .vsix without npm or vsce."""
import json
import sys
import zipfile
from pathlib import Path

here = Path(__file__).parent
publisher = sys.argv[1] if len(sys.argv) > 1 else "local"  # your Marketplace publisher ID
number = lambda default, text: {"type": "integer", "minimum": 0, "default": default,
                                "scope": "application", "markdownDescription": text}
boolean = lambda text: {"type": "boolean", "default": True, "scope": "application",
                        "markdownDescription": text}
amount = {"type": "number", "minimum": 0, "default": 0, "scope": "application",
          "markdownDescription": "Most estimated US dollars one Claude Code chat may use. `0` is off."}
commands = {"install": "Install Hooks", "uninstall": "Remove Hooks", "showUsage": "Show Usage",
            "dashboard": "Dashboard",
            "openHandoff": "Open Latest Handoff", "continueChat": "Continue in New Chat",
            "weeklyReport": "Weekly Report", "recommendLimit": "Suggest a Turn Limit",
            "openSettings": "Open Settings"}
package = {
    "name": "turnkeeper", "displayName": "TurnKeeper", "publisher": publisher,
    "repository": {"type": "git", "url": "https://github.com/bergerlijk07/TurnKeeper.git"},
    "categories": ["Other"], "keywords": ["claude", "copilot", "hooks", "usage", "handoff"], "version": "1.1.0",
    "description": "Turn limits, usage warnings and handoff files for Claude Code and Copilot",
    "engines": {"vscode": "^1.80.0"}, "main": "./extension.js",
    "activationEvents": ["onStartupFinished", "onUri"], "extensionKind": ["workspace"],
    "contributes": {
        "commands": [{"command": f"turnkeeper.{k}", "title": v, "category": "TurnKeeper"}
                     for k, v in commands.items()],
        "configuration": {"title": "TurnKeeper", "properties": {
            "turnkeeper.enabled": boolean("Run the checks."),
            "turnkeeper.autoInstallHooks": boolean("Install the hooks when VS Code starts, if missing. This edits your user-level Claude Code and Copilot hook settings."),
            "turnkeeper.warnAt": number(15, "Turn in a chat at which to warn and write a handoff. `0` is off."),
            "turnkeeper.limit": number(25, "Most turns allowed in one chat. `0` is no limit."),
            "turnkeeper.dailyWarn": number(50, "Warn at this many turns in a day. `0` is off."),
            "turnkeeper.totalWarn": number(500, "Warn at this many turns in total. `0` is off."),
            "turnkeeper.notifications": boolean("Show macOS pop-ups for usage warnings."),
            "turnkeeper.tokenLimit": number(0, "Most tokens one Claude Code chat may use, counting cached input. `0` is off."),
            "turnkeeper.costLimit": amount,
            "turnkeeper.savePrompts": boolean("Keep prompts and replies in handoff files. Off also turns off the new-topic and going-in-circles checks."),
            "turnkeeper.topicNudge": boolean("Suggest a new chat when a prompt looks unrelated to the chat so far."),
            "turnkeeper.promptCoach": boolean("Stop a vague prompt such as 'do the above' once, without counting it."),
        }},
    },
}
(here / "package.json").write_text(json.dumps(package, indent=2) + "\n")

manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{package['name']}" Version="{package['version']}" Publisher="{package['publisher']}"/>
    <DisplayName>{package['displayName']}</DisplayName>
    <Description xml:space="preserve">{package['description']}</Description>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{package['engines']['vscode']}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
    </Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>
"""
types = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
""" + "".join(f'<Default Extension="{e}" ContentType="{t}"/>' for e, t in [
    (".json", "application/json"), (".js", "application/javascript"), (".py", "text/plain"),
    (".md", "text/markdown"), (".vsixmanifest", "text/xml")]) + "\n</Types>\n"

out = here / f"{package['name']}-{package['version']}.vsix"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("extension.vsixmanifest", manifest)
    z.writestr("[Content_Types].xml", types)
    for name in ["package.json", "extension.js", "dashboard.js", "turn_limit.py", "README.md"]:
        z.write(here / name, f"extension/{name}")
print("Built", out)
