# TurnKeeper

Turn limits, usage warnings and session handoff files for Claude Code and GitHub Copilot in VS Code.
An independent project, not affiliated with Anthropic, GitHub or Microsoft.

## Features
- Warns at a set turn in a chat and has the agent write a handoff summary.
- Limits turns per chat. Claude Code blocks the prompt; Copilot may only deny tool calls.
- Warns on daily and all-time turn counts. Turns are not tokens or cost.
- Status bar count of today's turns.

## Requirements
macOS or Linux, `python3`, and the Claude Code and/or GitHub Copilot extension. Pop-ups are macOS only.
Windows is not supported.

## Getting started
1. Install the extension. It adds its hooks automatically and tells you.
2. Start a new chat.

To stop this, run **TurnKeeper: Remove Hooks**, which also turns off **Auto Install Hooks**.

## Settings
Search "TurnKeeper" in Settings. Defaults: warn at turn 15, limit 25, daily warning 50,
total warning 500. `0` turns a check off.

## What it changes on your computer
- Adds hooks to `~/.claude/settings.json` (a backup is made first) and `~/.copilot/hooks/turnkeeper.json`.
- Stores its script, settings and turn counts in `~/.turnkeeper/`.
- Saves the start of each prompt, and Claude's last reply, in a `.handoffs/` folder in your project.
  The folder ignores itself in git. Delete it if your prompts contain anything sensitive.

The extension itself sends nothing over the network.

## Uninstall
Run **TurnKeeper: Remove Hooks** first, then uninstall the extension. Otherwise the hooks stay active.
