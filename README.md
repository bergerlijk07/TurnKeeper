# TurnKeeper

Turn limits, usage warnings and session handoff files for Claude Code and GitHub Copilot in VS Code.
An independent project, not affiliated with Anthropic, GitHub or Microsoft.

## Features
- Warns at a set turn in a chat and has the agent write a handoff summary.
- Limits turns per chat. Claude Code blocks the prompt; Copilot may only deny tool calls.
- Warns on daily and all-time turn counts. Turns are not tokens or cost.
- Dashboard (the **Dashboard** button in the status bar, or **TurnKeeper: Dashboard**): the limits that are set, totals, turns per day and recent chats, read from your own machine.
- Coaching (on the dashboard): where tokens went, such as long history, cache rebuilds or repeated prompts, and what to do about it. Token findings are Claude Code only.
- Status bar meter: this chat's turn out of the limit (or just the limit before a chat starts), and today's total. Hover to see the limits that are set; click it to open the dashboard. Warns on the last turn.
- **Continue in New Chat** opens a fresh chat with the handoff prompt filled in. You press send. The blocked message has a link that does the same, if your chat shows it as clickable.
- Token and cost budget per chat (Claude Code only, off by default).
- Suggests a fresh chat when the topic changes.
- Stops a vague prompt such as "do the above" once, without counting it. Send it again to use it.
- **Weekly Report** of projects and chats that used the most, or seemed to go in circles.
- **Suggest a Turn Limit** from your own history (needs 5 chats).
- Hides common passwords and keys in handoff files. You can turn prompt saving off.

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

- **Token Limit** and **Cost Limit** are per chat and off by default. Tokens include cached input, so
  long chats reach millions. Cost is an estimate from Anthropic list prices and is not your bill.
  A turn already running is not cut off; the next prompt is blocked.
- **Save Prompts** off keeps prompts and replies out of `.handoffs/`, and turns off the new-topic and
  going-in-circles checks.
- **Topic Nudge** and **Prompt Coach** are simple word checks, so they can be wrong.

## What it changes on your computer
- Adds hooks to `~/.claude/settings.json` (a backup is made first) and `~/.copilot/hooks/turnkeeper.json`.
- Stores its script, settings, turn counts and per-chat totals (no prompt text) in `~/.turnkeeper/`.
- Saves the start of each prompt, and Claude's last reply, in a `.handoffs/` folder in your project.
  The folder ignores itself in git. Common password and key formats are hidden, but not every secret
  will be caught. Delete the folder if your prompts contain anything sensitive.

The extension itself sends nothing over the network.

## Uninstall
Run **TurnKeeper: Remove Hooks** first, then uninstall the extension. Otherwise the hooks stay active.
