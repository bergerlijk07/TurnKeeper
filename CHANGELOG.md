# Changelog

## 1.1.0

First Marketplace release. Turn limits, usage warnings and session handoff files for Claude Code, Codex and GitHub Copilot in VS Code.

![TurnKeeper dashboard graphs, shown with made-up demo data](https://raw.githubusercontent.com/bergerlijk07/TurnKeeper/main/docs/dashboard.gif)

### Limits and warnings
- Turn limit per chat, with a warning before it. Limits can differ by project.
- Token and cost limits per chat (Claude Code; Codex has the token limit only).
- Daily, all-time and monthly budget warnings.
- Warnings for a large context or an expired cache, and a pause on vague prompts.
- Suggests a new chat when the topic changes.

### Handoffs and new chats
- Writes a handoff summary when a chat reaches its warning turn, or whenever you choose **Hand Off Now**.
- **Continue in New Chat** and a handoff history on the dashboard.
- A new Claude Code chat starts with the last handoff summary.
- Common passwords and keys are hidden in handoff files.

### Dashboard
- Turn and context meters, "Do this next" cards and coaching.
- Graphs of activity, tokens, cost, models and tools.
- A live list of tool calls, Claude plan limits and a weekly report.
- Imports past chats from the last 90 days, so the graphs are not empty on day one.

### Saving tokens
- Optional auto-compaction and trimming of long Bash output.
- Asks `/compact` to keep goals, decisions and next steps.
- Estimates what new chats and compaction saved (Claude Code).

### Setup and privacy
- Asks before adding its hooks. Uninstalling removes them after VS Code restarts.
- **Check Setup** shows what is installed.
- Your usage data is read and kept on your own computer.

### Good to know
- Some features work with only some agents. The README lists the differences.
- The **Organization** tab (Claude Enterprise admins) is experimental: it has not been tried against the real API.
- Windows support has not been tried on a real Windows machine.
