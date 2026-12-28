# TurnKeeper

Turn limits, usage warnings and session handoff files for Claude Code and GitHub Copilot in VS Code.
An independent project, not affiliated with Anthropic, GitHub or Microsoft.

## Features
- Warns at a set turn in a chat and has the agent write a handoff summary.
- Limits turns per chat. Claude Code blocks the prompt; Copilot may only deny tool calls.
- Warns on daily and all-time turn counts. Turns are not tokens or cost.
- Dashboard (the **Dashboard** button in the status bar, or **TurnKeeper: Dashboard**): the limits that are set, totals, turns per day and recent chats, read from your own machine.
- Coaching (on the dashboard): where tokens went, such as long history, cache rebuilds or repeated prompts, and what to do about it. Token findings are Claude Code only.
- Dashboard graphs: 13-week activity, cost and tokens per day, cost by token type and model, context
  per reply, most used tools and this week against last week. Token and cost graphs are Claude Code only.
- On startup, imports Claude Code chats from the last 90 days that are still on your computer, so the
  graphs include past use. Only numbers, model, tool and folder names are kept. Imported turns do not
  trigger warnings. Copilot history is not imported.
- Warns once when a chat's context reaches 150,000 tokens (Claude Code only).
- After a long break, stops a prompt once if the cache has expired and the context is large
  (Claude Code only). Send it again to go ahead.
- Status bar meter: this chat's turn out of the limit (or just the limit before a chat starts), and today's total. Hover to see the limits that are set; click it to open the dashboard. Warns on the last turn.
- **Continue in New Chat** opens a fresh chat with the handoff prompt filled in. You press send. The blocked message has a link that does the same, if your chat shows it as clickable.
- Token and cost budget per chat (Claude Code only, off by default).
- Suggests a fresh chat when the topic changes.
- Stops a vague prompt such as "do the above" once, without counting it. Send it again to use it.
- **Weekly Report** of projects and chats that used the most, or seemed to go in circles.
- **Suggest a Turn Limit** from your own history (needs 5 chats).
- Hides common passwords and keys in handoff files. You can turn prompt saving off.

## Requirements
macOS or Linux with `python3` (Windows with `python` on the PATH is new and not yet tried on a real machine), and the Claude Code and/or GitHub Copilot extension. Pop-ups are macOS only.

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
- Stores its script, settings, turn counts and per-chat totals (numbers, model and tool names, no prompt text) in `~/.turnkeeper/`.
- Saves the start of each prompt, and Claude's last reply, in a `.handoffs/` folder in your project.
  The folder ignores itself in git. Common password and key formats are hidden, but not every secret
  will be caught. Delete the folder if your prompts contain anything sensitive.

The extension itself sends nothing over the network.

## Development
Needs Python 3 and Node 22. No npm packages.

```bash
python3 -m unittest discover -s tests   # hook tests
node --test tests/test_dashboard.js     # dashboard tests
python3 build.py                        # builds the .vsix
```

`build.py` also writes `package.json`, so change settings and commands there.
GitHub Actions runs these on Ubuntu, macOS and Windows for each pull request.

## Releasing
1. In `build.py`, raise `version`, then run `python3 build.py`.
2. In `CHANGELOG.md`, rename `Unreleased` to the new version, for example `## 1.2.0`.
3. Merge to `main`, then tag it and push the tag:

```bash
git switch main && git pull && git tag v1.2.0 && git push origin v1.2.0
```

GitHub Actions runs the tests, builds the `.vsix` and saves a **draft** GitHub release, using that
CHANGELOG section as the notes. Check the draft under **Releases** and click **Publish release**.
Nothing is public until you do. It does not publish to the VS Code Marketplace.

## Uninstall
Run **TurnKeeper: Remove Hooks** first, then uninstall the extension. Otherwise the hooks stay active.
