# Changelog

## 1.5.0
- TurnKeeper now asks before it adds its hooks, instead of adding them on startup.
- Uninstalling the extension removes the hooks, after VS Code restarts.
- Agent settings files are replaced in one step, so an interrupted write cannot leave them half written.
- The Organization tab is marked experimental: it has not been tried against the real API.
- MIT license. The publisher is now `bergerlijk07`: if you installed an earlier `.vsix`, uninstall it first.

## 1.4.0
![TurnKeeper dashboard graphs, shown with made-up demo data](https://raw.githubusercontent.com/bergerlijk07/TurnKeeper/main/docs/dashboard.gif)

- **Organization** tab for Claude Enterprise admins: usage across all users for the last 30 days, with CSV export.
- The new-topic suggestion now lets the Claude Code or Codex agent judge whether a prompt is unrelated, so it
  catches short changes of subject. Copilot keeps the word check, which now counts the words in replies.

## 1.3.0
- **Hand Off Now**, a handoff history on the dashboard and **Check Setup**.
- Limits for particular projects, and an option to restart the turn count after compaction.
- Dashboard estimate of what new chats and compaction saved (Claude Code).
- `.handoffs/` is made only when a chat needs it. Chat notes moved to `~/.turnkeeper/state/`.
- Handoff files TurnKeeper wrote are deleted after 90 days by default.
- Hides more secret formats: `DB_PASS`, private keys, `Authorization: Basic`, `curl -u`, npm and GitLab tokens.
- A clear message when Python is missing. An icon, and the README on the extension page.

## 1.2.0
- Redesigned dashboard: turn and context meters, "Do this next" cards, sections and chart takeaways.
- Optional auto-compaction by context size for Claude Code and Codex, with a warning before it.
- Codex support: turn limits, handoff files, tool calls, tokens, plan limits and past chats.
- A live list of tool calls on the dashboard.
- Copilot tokens, credits and estimated cost, and what filled the latest request's context.
- A new Claude Code chat starts with the last handoff summary, and `/compact` is asked to keep key facts.
- Optional trimming of long Bash output (Claude Code).
- Monthly budget warnings, and Claude plan limits from the status line.
- Imports past Claude Code and Copilot chats so the graphs show earlier use.
- Warns once when a chat's context grows large, and stops one prompt after the cache has expired.
- Dashboard graphs: activity heatmap, cost and tokens per day, cost by token type and by model,
  context per reply, most used tools and a week-on-week comparison.
- Windows hook commands and file locking (not yet tried on a real Windows machine).

## 1.1.0
- Turn limits, budgets, dashboard, coaching and Continue in New Chat.
