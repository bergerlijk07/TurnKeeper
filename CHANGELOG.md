# Changelog

## Unreleased
- Redesigned dashboard: turn and context meters, "Do this next" cards, sections and chart takeaways.
- Optional auto-compaction by context size for Claude Code and Codex, with a warning before it.

## 1.2.0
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
