# TurnKeeper

Turn limits, usage warnings and session handoff files for Claude Code, Codex and GitHub Copilot in VS Code.
An independent project, not affiliated with Anthropic, OpenAI, GitHub or Microsoft.

![TurnKeeper dashboard graphs, shown with made-up demo data](docs/dashboard.gif)

*Dashboard graphs, shown with made-up demo data.*

## Features
- Warns at a set turn in a chat and has the agent write a handoff summary.
- **Hand Off Now** puts a summary request on your clipboard at any point: paste it into the chat and send.
  It does not count as a turn. A pop-up offers it when a chat's context grows large.
- The dashboard lists past handoffs. **Continue from this one** opens a new chat for that one.
- **Check Setup** shows what is installed and when each agent's hook last ran.
- **Set Limits for This Project** gives one folder its own turn limit. The `projectLimits` setting also takes
  token and cost limits. They are kept in your user settings, so a cloned repository cannot change them.
- The dashboard estimates what new chats and compaction kept from being read again (Claude Code only).
- Can start the turn count again when a chat is compacted (**Compact Reset**, off by default). Claude Code and Codex.
- Limits turns per chat. Claude Code and Codex block the prompt; Copilot may only deny tool calls.
- Warns on daily and all-time turn counts. Turns are not tokens or cost.
- Dashboard (the **Dashboard** button in the status bar, or **TurnKeeper: Dashboard**): the limits that are set, totals, turns per day and recent chats, read from your own machine.
- Coaching (on the dashboard): where tokens went, such as long history, cache rebuilds or repeated prompts, and what to do about it.
- The dashboard reads top to bottom: what is left in the latest chat, what to do next, then usage, costs
  and history. Each chart has a one-line takeaway.
- Dashboard graphs: 13-week activity, cost and tokens per day, cost by token type and model, context
  per reply, most used tools and this week against last week. The token type and tool charts are Claude Code only.
- On startup, imports Claude Code and VS Code Copilot chats from the last 90 days that are still on your computer, so the
  graphs include past use. Only numbers, model, tool and folder names are kept. Imported turns do not
  trigger warnings. Copilot tokens and credits are read
  from the same chat files and refreshed every minute.
- Copilot cost is its recorded credits at $0.01 each. Tokens count each request's last prompt and reply,
  so a request that used several tools may have used more. Check your GitHub billing page for the bill.
- Lists tool calls on the dashboard as they happen: time, tool, what it worked on, project and agent.
  The last few hundred are kept in `~/.turnkeeper/calls.jsonl`, with common secrets hidden.
- Shows what filled the latest Copilot request's context (instructions, tools, messages).
- A new Claude Code chat starts with the last handoff summary of that project, if under a day old.
- Asks Claude Code's `/compact` to keep the goal, decisions, changed files and next steps.
- Can shorten long Bash output before Claude reads it (**Trim Output**, off by default). A copy with
  secrets hidden is kept in `.handoffs/output` for 7 days.
- Warns at 80% and 100% of a **Monthly Budget** covering both tools (off by default).
- Shows Claude plan limits. Claude Code reports them only through its status line, so TurnKeeper adds one
  if you have none (not on Windows). Claude Pro, Max and similar plans only.
- Warns once when a chat's context reaches 150,000 tokens (Claude Code only).
- Can compact a long chat automatically (**Auto Compact**, off by default). Set a size in tokens, at least
  100,000, and TurnKeeper writes it to Claude Code's `autoCompactWindow` and Codex's
  `model_auto_compact_token_limit`. It warns once at 80% of that size, when you send a prompt, so one very
  long reply can reach compaction without a warning. A value you set yourself is not changed. Start a new
  chat after changing it.
- After a long break, stops a prompt once if the cache has expired and the context is large
  (Claude Code only). Send it again to go ahead.
- Status bar meter: this chat's turn out of the limit (or just the limit before a chat starts), and today's total. Hover to see the limits that are set; click it to open the dashboard. Warns on the last turn.
- **Continue in New Chat** opens a fresh chat with the handoff prompt filled in. You press send. The blocked message has a link that does the same, if your chat shows it as clickable.
- Token and cost budget per chat (Claude Code only, off by default).
- Suggests a fresh chat when the topic changes. Nothing is blocked ([how, and its limits](#new-topic-suggestion)).
- Stops a vague prompt such as "do the above" once, without counting it. Send it again to use it.
- **Weekly Report** of projects and chats that used the most, or seemed to go in circles.
- **Suggest a Turn Limit** from your own history (needs 5 chats).
- Hides common passwords and keys in handoff files. You can turn prompt saving off.

## New-topic suggestion
The hook compares the words in your prompt with those in earlier prompts and replies, on your computer and
stored as hashes. It starts after 2 earlier prompts.

- **Claude Code and Codex:** when a prompt shares few of those words (a quarter or less), the hook adds a short
  note asking the agent to judge. The agent has the whole chat, so it decides whether the prompt is really
  unrelated, and if so ends its reply by suggesting a new chat. No extra request is made.
- **Copilot:** only the words are compared, and a pop-up is shown, at most once per chat.

Limits:
- The agent can judge wrongly, or leave the suggestion out.
- The note adds about 80 input tokens to each prompt it is added to, and stays in the chat's context.
- The agent is not asked if the prompt shares many words with the chat, so a change of subject that reuses
  them is missed. This gets more likely as a chat grows.
- Only English-style words (a to z) are read.
- In Copilot the word check is often wrong: new wording for the same project can set it off, and short
  changes of subject are missed.
- **Topic Nudge** turns it off. So does turning **Save Prompts** off.

## Organization usage (experimental, Claude Enterprise admins)
This tab has not yet been tried against the real API, so expect problems, and please report them.

The dashboard's **Organization** tab shows the last 30 days across all users: seats and active users, cost by
day, product and model, and each user's messages, Claude Code sessions, commits, pull requests, tokens and cost.

1. The primary owner turns on the Analytics API in claude.ai (**Organization settings** > **API**) and creates a
   key with the `read:analytics` scope.
2. Run **TurnKeeper: Connect Organization** and paste the key.

- The key is kept in VS Code's secret storage and sent only to `api.anthropic.com`. Do not share it, and do not
  use a Compliance Access Key: this tab does not need access to anyone's chats.
- Usage is held in memory, and written to disk only when you choose **Export CSV**. The export holds personal
  data, so check your company's privacy rules.
- It is not live: activity is about a day behind, and cost a few hours. On seat-based plans, cost and tokens cover
  usage credits only. Cost and token reports are not available to HIPAA-ready organizations.
- It only reports. It cannot set limits for other people. Claude Console (API) and Team organizations, Copilot
  and Codex are not covered.

## Codex
Codex runs a new hook only after you trust it: run `/hooks` in Codex (or Settings > Hooks in the Codex app)
once, and again whenever the hook command changes.

- Works: turn counts and limits, handoff files and loading the last one, tool call list, tokens, context
  size and warning, auto-compaction, token limit, plan limits, and import of past chats.
- Not available: cost estimates (no Codex prices are built in, so it shows a dash), the cost limit, output
  trimming, the cold cache check, compaction guidance and the status line.
- Continue in New Chat opens a new Codex chat and puts the handoff prompt on your clipboard.
- Older chats are compressed by Codex. Reading them needs Python 3.14 or the `zstd` command.

## Requirements
macOS or Linux with `python3` (Windows with `python` on the PATH is new and not yet tried on a real machine), and Claude Code, Codex and/or GitHub Copilot. Pop-ups are macOS only.

## Getting started
1. Install the extension.
2. Choose **Install Hooks** when it asks, or run **TurnKeeper: Install Hooks** later.
3. Start a new chat.

To remove them, run **TurnKeeper: Remove Hooks**, which also turns off **Auto Install Hooks**.

## Settings
Search "TurnKeeper" in Settings. Defaults: warn at turn 15, limit 25, daily warning 50,
total warning 500. `0` turns a check off.

- **Token Limit** and **Cost Limit** are per chat and off by default. Tokens include cached input, so
  long chats reach millions. Cost is an estimate from Anthropic list prices and is not your bill.
  A turn already running is not cut off; the next prompt is blocked.
- **Save Prompts** off keeps prompts and replies out of `.handoffs/`, and turns off the new-topic and
  going-in-circles checks.
- **Prompt Coach** is a simple word check, so it can be wrong. So is **Topic Nudge** in Copilot.

## What it changes on your computer
- Adds hooks to `~/.claude/settings.json` (a backup is made first) `~/.copilot/hooks/turnkeeper.json`
  and, if you have Codex, `~/.codex/hooks.json`.
- Adds a status line to Claude Code if you have none, to read your plan limits.
- Reads VS Code's chat files for Copilot's turns, tokens and credits, and Codex's for its turns, tokens and plan limits.
- Stores its script, settings, turn counts and per-chat totals (numbers, model and tool names, no prompt text) in `~/.turnkeeper/`. The tool call
  list there also holds file paths and commands; turn off **Tool Log** or **Save Prompts** to stop that.
- Saves the start of each prompt, and the agent's last reply, in `~/.turnkeeper/state/`. A `.handoffs/`
  folder is made in your project only when a chat needs a handoff file, and ignores itself in git.
  Common password and key formats are hidden, but not every secret will be caught.
- Deletes chat notes and the handoff files it wrote after 90 days (**Handoff Days**; `0` keeps them).
  Files you put in `.handoffs/` yourself are left alone.

The extension sends nothing over the network, unless you connect an organization (below).

## Development
Needs Python 3 and Node 22. The extension has no npm dependencies; building the `.vsix` fetches `vsce` with `npx`.

```bash
python3 -m unittest discover -s tests   # hook tests
node --test tests/test_dashboard.js tests/test_org.js   # dashboard and organization tests
python3 build.py                        # builds the .vsix
```

`build.py` also writes `package.json`, so change settings and commands there.
GitHub Actions runs these on Ubuntu, macOS and Windows for each pull request.

## Releasing
1. In `build.py`, raise `version`, then run `python3 build.py`.
2. In `CHANGELOG.md`, give the new version its own heading, for example `## 1.5.0`.
3. Merge to `main`, then tag it and push the tag:

```bash
git switch main && git pull && git tag v1.2.0 && git push origin v1.2.0
```

GitHub Actions runs the tests, builds the `.vsix` and saves a **draft** GitHub release, using that
CHANGELOG section as the notes. Check the draft under **Releases** and click **Publish release**.
Nothing is public until you do. Publishing the release also uploads the `.vsix` to the VS Code Marketplace,
unless it is marked as a pre-release.

## Uninstall
Uninstall the extension and restart VS Code: that removes the hooks. Disabling the extension does not, so run
**TurnKeeper: Remove Hooks** for that. Usage counts stay in `~/.turnkeeper/`.
