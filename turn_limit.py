#!/usr/bin/env python3
"""Count turns per agent session, warn, limit, and write a handoff document.

Works from hook JSON on stdin (Claude Code and GitHub Copilot in VS Code).
Settings (environment variables): TURN_WARN (15), TURN_LIMIT (25),
TURN_DAILY_WARN (50), TURN_TOTAL_WARN (500), TURN_NOTIFY (1, macOS pop-ups),
TURN_TOKEN_LIMIT (0) and TURN_COST_LIMIT (0, US dollars) per chat, TURN_CONTEXT_WARN (150000);
the last three are Claude Code only.
Install for all projects:  python3 turn_limit.py --install
Remove the hooks:          python3 turn_limit.py --uninstall
Show usage counts:         python3 turn_limit.py --usage
Show the last 7 days:      python3 turn_limit.py --report
Suggest a turn limit:      python3 turn_limit.py --recommend
Import past chats:         python3 turn_limit.py --import
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

CONFIG = Path.home() / ".turnkeeper" / "config.json"  # written by the VS Code extension


def load_config():
    try:
        data = json.loads(CONFIG.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


SETTINGS = load_config()


def number(env, key, default):
    """Environment variable first, then the config file. 0 turns a check off."""
    for value in (os.environ.get(env), SETTINGS.get(key)):
        try:
            return int(value)
        except (TypeError, ValueError):
            pass
    return default


WARN = number("TURN_WARN", "warnAt", 15)
LIMIT = number("TURN_LIMIT", "limit", 25)
MARK = "[turn-limit]"  # tags the prompt this hook itself generates
DAILY_WARN = number("TURN_DAILY_WARN", "dailyWarn", 50)
TOTAL_WARN = number("TURN_TOTAL_WARN", "totalWarn", 500)
USAGE = Path.home() / ".turnkeeper" / "usage.json"  # shared by all projects


def money(env, key):
    """Like number(), for a dollar amount. 0 means off."""
    for value in (os.environ.get(env), SETTINGS.get(key)):
        try:
            return float(value)
        except (TypeError, ValueError):
            pass
    return 0.0


TOKEN_LIMIT = number("TURN_TOKEN_LIMIT", "tokenLimit", 0)
COST_LIMIT = money("TURN_COST_LIMIT", "costLimit")
SAVE_PROMPTS = SETTINGS.get("savePrompts", True) is not False
TOPIC_NUDGE = SETTINGS.get("topicNudge", True) is not False
PROMPT_COACH = SETTINGS.get("promptCoach", True) is not False
CONTEXT_WARN = number("TURN_CONTEXT_WARN", "contextWarn", 150_000)
CACHE_WARN = SETTINGS.get("cacheWarn", True) is not False
COLD_CONTEXT = 50_000  # tokens; below this an expired cache costs little to rebuild
CONTINUE_LINK = SETTINGS.get("continueLink")  # opens the extension, which starts the new chat


def next_step(sid, doc):
    """What a blocked user can do. The link needs the VS Code extension."""
    manual = f"start a new chat and attach {doc}"
    if not CONTINUE_LINK:
        return f"Run TurnKeeper: Continue in New Chat, or {manual}"
    return f"Continue in New Chat: {CONTINUE_LINK}?session={quote(sid)}\nOr {manual}"
SESSIONS = Path.home() / ".turnkeeper" / "sessions.json"  # numbers only, no prompt text


@contextmanager
def locked(path):
    """Keep two chats from overwriting each other's counts."""
    path.parent.mkdir(exist_ok=True)
    with open(path.with_suffix(".lock"), "w") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)  # released when the file closes
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def save_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


# Secrets. Best effort: unusual formats can still get through.
SECRETS = [re.compile(p, f) for p, f in (
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    (r"\b(sk-[A-Za-z0-9_-]{16,}|[rs]k_(live|test)_[A-Za-z0-9]{16,})", 0),
    (r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", 0),
    (r"\b(AKIA|ASIA)[A-Z0-9]{16}\b", 0),
    (r"\bAIza[A-Za-z0-9_-]{30,}", 0),
    (r"\bxox[abprs]-[A-Za-z0-9-]{10,}", 0),
    (r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}", 0),
)]
BEARER = re.compile(r"\b(Bearer)\s+[A-Za-z0-9._~+/-]{12,}=*", re.I)
URL_LOGIN = re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)")
# name=value, name: value, "name is value". Plain numbers are left alone.
ASSIGNED = re.compile(
    r"""((?:password|passwd|passcode|pwd|secret|token|api[_-]?key|access[_-]?key)"""
    r"""[A-Za-z0-9_]*["']?(?:\s*[:=]\s*|\s+is\s+))(?!\d+\b)(?!\[hidden\])"""
    r"""("[^"\n]{4,}"|'[^'\n]{4,}'|[^\s"',;]{6,})""", re.I)


def redact(text):
    for pattern in SECRETS:
        text = pattern.sub("[hidden]", text)
    text = BEARER.sub(r"\1 [hidden]", text)
    text = URL_LOGIN.sub(r"\1[hidden]\2", text)
    return ASSIGNED.sub(r"\1[hidden]", text)


# USD per million tokens: input, 5-minute cache write, 1-hour cache write, cache read, output.
# From platform.claude.com/docs pricing, December 2026. Standard speed, global routing.
PRICES = {
    "claude-fable-5-2": (8, 10, 16, .2, 40),
    "claude-fable-5-1": (10, 12.5, 20, .25, 50),
    "claude-fable-5": (10, 12.5, 20, 1, 50),
    "claude-opus-5-6": (4, 5, 8, .2, 20),
    "claude-opus-5-5": (4, 5, 8, .2, 20),
    "claude-opus-5": (5, 6.25, 10, .5, 25),
    "claude-opus-4-8": (5, 6.25, 10, .5, 25),
    "claude-opus-4-7": (5, 6.25, 10, .5, 25),
    "claude-opus-4-6": (5, 6.25, 10, .5, 25),
    "claude-opus-4-5": (5, 6.25, 10, .5, 25),
    "claude-sonnet-5-6": (2, 2.5, 4, .1, 10),
    "claude-sonnet-5-5": (2, 2.5, 4, .1, 10),
    "claude-sonnet-5": (2, 2.5, 4, .2, 10),
    "claude-sonnet-4-6": (3, 3.75, 6, .3, 15),
    "claude-sonnet-4-5": (3, 3.75, 6, .3, 15),
    "claude-haiku-5-5": (.1, .125, .2, .01, .5),
    "claude-haiku-4-5": (1, 1.25, 2, .1, 5),
}
HAIKU_LONG = (.5, .625, 1, .05, 2.5)  # Haiku 5.5, prompts over 100,000 tokens


def transcript_usage(path):
    """(tokens, dollars, some model had no price, where it went) for a Claude Code chat
    and its subagents. The last is numbers and a model name only, for the coaching tips."""
    main_file = Path(path)
    messages = {}
    tools = {}  # tool call ID -> tool name
    big = []  # days of very large tool results, which every later turn re-sends
    for file in [main_file, *main_file.with_suffix("").glob("subagents/*.jsonl")]:
        try:
            lines = file.open(errors="replace")
        except OSError:
            continue
        with lines:
            for number_, line in enumerate(lines):
                try:
                    entry = json.loads(line)
                    message = entry["message"]
                    if entry["type"] == "assistant" and message.get("usage"):
                        # One reply spans several lines; the last has the final counts.
                        messages[message.get("id") or (file, number_)] = (
                            file == main_file, entry.get("timestamp"), message)
                        content = message.get("content")
                        for part in content if isinstance(content, list) else []:
                            if isinstance(part, dict) and part.get("type") == "tool_use":
                                tools[part.get("id")] = str(part.get("name"))
                    elif entry["type"] == "user" and file == main_file:
                        big += [local_day(entry.get("timestamp")) for part in message["content"]
                                if isinstance(part, dict) and part.get("type") == "tool_result"
                                and result_size(part) > BIG_RESULT]
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
    tokens, cost, unpriced = 0, 0.0, False
    kinds = {"input": 0.0, "write": 0.0, "read": 0.0, "output": 0.0}
    subagents, peak, rebuilds, replies, models = 0.0, 0, 0, 0, {}
    days, timeline = {}, []  # day -> [tokens, dollars, rebuilds, big results]
    context, last_reply, lifetime, last_model = 0, 0, 300, ""
    for main, stamp, message in messages.values():
        use = message["usage"]
        fresh = use.get("input_tokens") or 0
        write = use.get("cache_creation_input_tokens") or 0
        read = use.get("cache_read_input_tokens") or 0
        out = use.get("output_tokens") or 0
        hour = (use.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
        tokens += fresh + write + read + out
        day = days.setdefault(local_day(stamp), [0, 0.0, 0, 0])
        day[0] += fresh + write + read + out
        if main:
            replies += 1
            peak = max(peak, fresh + write + read)
            # Most of the context written again, not read: the cache had expired or changed.
            rebuilt = replies > 1 and write >= 20_000 and write > read
            rebuilds += rebuilt
            day[2] += rebuilt
        model = re.sub(r"(-\d{8})?(\[1m\])?$", "", str(message.get("model")))
        if main and fresh + write + read:
            context, last_reply, last_model = fresh + write + read, epoch(stamp), model
            timeline.append(context)
            if write:
                lifetime = 3600 if hour else 300
        price = PRICES.get(model)
        if model == "claude-haiku-5-5" and fresh + write + read > 100_000:
            price = HAIKU_LONG
        if price:
            parts = {"input": fresh * price[0], "write": (write - hour) * price[1] + hour * price[2],
                     "read": read * price[3], "output": out * price[4]}
            for kind, value in parts.items():
                kinds[kind] += value / 1_000_000
            spent = sum(parts.values()) / 1_000_000
            cost += spent
            day[1] += spent
            models[model] = models.get(model, 0) + spent
            if not main:
                subagents += spent
        elif fresh + write + read + out:
            unpriced = True
    detail = {kind: round(value, 4) for kind, value in kinds.items()}
    for name in big:
        days.setdefault(name, [0, 0.0, 0, 0])[3] += 1
    days.pop("", None)  # entries without a time
    names = list(tools.values())
    detail.update(subagents=round(subagents, 4), peak=peak, rebuilds=rebuilds, bigResults=len(big),
                  model=max(models, key=models.get) if models else "",
                  models={name: round(value, 4) for name, value in models.items()},
                  days={name: [t, round(c, 4), r, b] for name, (t, c, r, b) in days.items()},
                  tools={name: names.count(name) for name in set(names)},
                  timeline=timeline[-60:], context=context, lastReply=last_reply,
                  lifetime=lifetime, lastModel=last_model)
    return tokens, cost, unpriced, detail


BIG_RESULT = 40_000  # characters, roughly 10,000 tokens


def epoch(stamp):
    """Seconds since 1970 for a transcript time such as 2026-12-28T06:12:00.000Z, or 0."""
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0


def local_day(stamp):
    seconds = epoch(stamp)
    return f"{datetime.fromtimestamp(seconds):%Y-%m-%d}" if seconds else ""


def cold_cache(detail):
    """Estimated dollars to write a large, expired context again, or None if not cold."""
    context, last = detail.get("context", 0), detail.get("lastReply", 0)
    if context < COLD_CONTEXT or not last or time.time() - last <= detail.get("lifetime", 300):
        return None
    price = PRICES.get(detail.get("lastModel"))
    if not price:
        return 0.0
    return context * price[2 if detail.get("lifetime") == 3600 else 1] / 1_000_000


def result_size(part):
    """Characters of text in a tool result. Images are left out."""
    content = part.get("content")
    if isinstance(content, str):
        return len(content)
    return sum(len(str(item.get("text", ""))) for item in content or [] if isinstance(item, dict))


def short(count):
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    return f"{count / 1000:.0f}k" if count >= 1000 else str(count)


def budget_used(state):
    """(highest share of a budget used, description). Share 0 when no budget is set."""
    used = [(0.0, "")]
    if TOKEN_LIMIT > 0:
        used.append((state["tokens"] / TOKEN_LIMIT,
                     f"{short(state['tokens'])} of {short(TOKEN_LIMIT)} tokens"))
    if COST_LIMIT > 0:
        used.append((state["cost"] / COST_LIMIT,
                     f"about ${state['cost']:.2f} of ${COST_LIMIT:.2f}"))
    return max(used)


STOPWORDS = set("""the and for that this with you your are was but not can have has from what
how why when where will would could should please just also into its it's then than them they
there here make now one two all any some more need want like use using get add let me my our""".split())


def words(prompt):
    return {w for w in re.findall(r"[a-z][a-z0-9_']{2,}", prompt.lower()) if w not in STOPWORDS}


def hashed(items):
    return sorted(hashlib.sha256(w.encode()).hexdigest()[:10] for w in items)


VAGUE = re.compile(
    r"(?:(?:please|pls|can you|could you)\s+)*"
    r"(?:(?:do|fix|change|update|redo|finish|improve|make)\s+(?:the\s+)?(?:above|that|this|it|these|those)"
    r"(?:\s+(?:better|work|again))?"
    r"|(?:the\s+)?same\s+(?:as\s+)?(?:before|above|thing)(?:\s+again)?)"
    r"(?:\s+(?:please|pls))?")


def vague(prompt):
    text = " ".join(re.sub(r"[^a-z ]", " ", prompt.lower()).split())
    # "do it" and "do that" usually answer the agent's question, so let them through.
    return text not in ("do it", "do that", "do this") and bool(VAGUE.fullmatch(text))


STUCK = re.compile(r"still (not|does|is|broken|failing|wrong)|same (error|problem|issue)|"
                   r"(not|n't) work(ing|ed)?\b|try (that |it )?again", re.I)


def compare(state, prompt):
    """Return (went in circles, looks like a new topic) and remember this prompt's words."""
    new = set(hashed(words(prompt)))
    seen = [set(item) for item in state["words"]]
    repeat = bool(STUCK.search(prompt)) or any(
        len(new) >= 4 and len(new & old) / len(new | old) >= .6 for old in seen)
    everything = set().union(*seen) if seen else set()
    topic = len(seen) >= 3 and len(new) >= 8 and not new & everything
    if SAVE_PROMPTS:
        state["words"].append(sorted(new))
    return repeat, topic


def record(sid, root, tool, state, doc, **extra):
    """Numbers the status bar and reports need. Never prompt text."""
    with locked(SESSIONS):
        sessions = read_sessions()
        now = datetime.now().isoformat(timespec="seconds")
        entry = sessions.get(sid, {"started": now})
        turns = min(state["turns"], LIMIT) if LIMIT > 0 else state["turns"]
        entry.update(project=str(root), tool=tool, turns=turns, limit=LIMIT, updated=now,
                     tokens=state["tokens"], cost=round(state["cost"], 4),
                     costPartial=state["unpriced"], repeats=state["repeats"],
                     handoff=str(doc), detail=state["detail"], **extra)
        sessions[sid] = entry
        oldest = (datetime.now() - timedelta(days=90)).isoformat()
        save_json(SESSIONS, {k: v for k, v in sessions.items() if v.get("updated", "") >= oldest})


def read_sessions():
    try:
        data = json.loads(SESSIONS.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def report():
    since = (datetime.now() - timedelta(days=7)).isoformat()
    chats = [(k, v) for k, v in read_sessions().items() if v.get("updated", "") >= since]
    lines = ["# TurnKeeper: last 7 days", ""]
    if not chats:
        return "\n".join(lines + ["No chats recorded yet."])

    def name(sid, chat):
        return f"{Path(chat['project']).name} · {chat['updated'][:10]} · `{sid[:8]}`"

    def row(items):
        cost = sum(c.get("cost", 0) for c in items)
        return (f"{len(items)} | {sum(c.get('turns', 0) for c in items)} | "
                f"{short(sum(c.get('tokens', 0) for c in items))} | ${cost:.2f}")

    projects = {}
    for _, chat in chats:
        projects.setdefault(chat["project"], []).append(chat)
    head = ["| Chats | Turns | Tokens | Est. cost |", "|---|---|---|---|"]
    lines += head + [f"| {row([c for _, c in chats])} |", "", "## By project", "",
                     "| Project | " + head[0][2:], "|---" + head[1]]
    lines += [f"| {Path(p).name} | {row(v)} |" for p, v in sorted(
        projects.items(), key=lambda kv: -sum(c.get("tokens", 0) + c.get("turns", 0) for c in kv[1]))]
    lines += ["", "## Chats that used the most", ""]
    top = sorted(chats, key=lambda kv: (-kv[1].get("tokens", 0), -kv[1].get("turns", 0)))[:5]
    lines += [f"- {name(k, c)}: {c.get('turns', 0)} turns, {short(c.get('tokens', 0))} tokens" for k, c in top]
    lines += ["", "## Chats that may have gone in circles", ""]
    stuck = sorted((kv for kv in chats if kv[1].get("repeats", 0) >= 2), key=lambda kv: -kv[1]["repeats"])
    lines += [f"- {name(k, c)}: {c['repeats']} repeated or \"still not working\" prompts"
              for k, c in stuck[:5]] or ["None spotted."]
    lines += ["", "_Tokens and cost cover Claude Code only, and cost is an estimate from list prices._"]
    return "\n".join(lines)


def recommend():
    chats = [c for c in read_sessions().values() if c.get("turns", 0) >= 2]
    if len(chats) < 5:
        return {"limit": None, "reason": f"Need at least 5 chats of history; there are {len(chats)}."}
    turns = sorted(c["turns"] for c in chats)
    hit = sum(1 for c in chats if c.get("blocked"))
    if LIMIT > 0 and hit / len(chats) >= .3:
        return {"limit": LIMIT + 5, "reason": f"{hit} of your {len(chats)} chats hit the limit of {LIMIT}."}
    limit = max(5, turns[(3 * len(turns) - 1) // 4])
    return {"limit": limit, "reason": f"3 in 4 of your last {len(chats)} chats finished within {limit} turns."}


def past_chat(path):
    """(project, turn times) from a Claude Code transcript. No prompt text is kept."""
    project, turns = "", []
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
                project = project or str(entry.get("cwd") or "")
                if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain") \
                        or entry.get("isCompactSummary"):
                    continue
                content = entry["message"]["content"]
                if isinstance(content, list):
                    if any(part.get("type") == "tool_result" for part in content):
                        continue
                    content = " ".join(str(part.get("text", "")) for part in content)
                # Commands, interruptions and this hook's own request are not turns.
                if not content.startswith(("<command-", "<local-command", "[Request interrupted", MARK)) \
                        and epoch(entry.get("timestamp")):
                    turns.append(epoch(entry["timestamp"]))
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
    return project, turns


def code_folders():
    """VS Code's user data folders, stable and Insiders."""
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        base = home / ".config"
    return [base / name / "User" for name in ("Code", "Code - Insiders")]


def copilot_chats():
    """Chat files VS Code keeps, both the .json and the newer .jsonl format."""
    for user in code_folders():
        for pattern in ("workspaceStorage/*/chatSessions/*.json*",
                        "globalStorage/emptyWindowChatSessions/*.json*",
                        "profiles/*/globalStorage/emptyWindowChatSessions/*.json*"):
            yield from user.glob(pattern)


def workspace_of(path):
    """The folder a chat belongs to, or "No folder" for a window without one."""
    try:
        data = json.loads((path.parent.parent / "workspace.json").read_text(encoding="utf-8"))
        uri = data.get("folder") or data["workspace"]
        return unquote(urlparse(uri).path).removesuffix(".code-workspace")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "No folder"


def past_copilot_chat(path):
    """(project, turn times) from a VS Code chat file. No prompt text is kept.

    A .jsonl file is a log: the first line is the whole chat, later lines change parts of it.
    """
    requests = []
    with path.open(encoding="utf-8", errors="replace") as file:
        for text in file if path.suffix == ".jsonl" else [file.read()]:
            try:
                entry = json.loads(text)
                if path.suffix == ".json":
                    requests = list(entry.get("requests") or [])
                elif entry["kind"] == 0:
                    requests = list(entry["v"].get("requests") or [])
                elif entry.get("k") == ["requests"]:
                    if entry["kind"] == 2:  # append, after cutting back to "i" if given
                        del requests[entry.get("i", len(requests)):]
                        requests += entry.get("v") or []
                    elif entry["kind"] == 1:
                        requests = list(entry["v"])
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
    turns = []
    for request in requests:
        try:
            if not request["message"]["text"].startswith(MARK) and request["timestamp"] > 0:
                turns.append(request["timestamp"] / 1000)  # milliseconds
        except (KeyError, TypeError, AttributeError):
            pass
    return workspace_of(path), turns


def import_history():
    """Fill the graphs from chats made before TurnKeeper recorded them. Safe to run again.

    Imported turns are stored apart from the live counts, so they never trigger a warning.
    """
    oldest = time.time() - 90 * 86400  # sessions older than this are pruned
    known = read_sessions()
    found = {}
    for path in (Path.home() / ".claude" / "projects").glob("*/*.jsonl"):
        sid = re.sub(r"[^A-Za-z0-9_-]", "", path.stem)
        if (known.get(sid, {}).get("detail") or {}).get("days"):
            continue
        try:
            if path.stat().st_mtime < oldest:
                continue
            project, turns = past_chat(path)
            if not turns:
                continue
            tokens, cost, unpriced, detail = transcript_usage(path)
        except OSError:
            continue
        found[sid] = ("claude", project, turns, {"tokens": tokens, "cost": round(cost, 4),
                                                 "costPartial": unpriced, "detail": detail})
    for path in copilot_chats():
        sid = re.sub(r"[^A-Za-z0-9_-]", "", path.stem)
        if sid in known:
            continue
        try:
            if path.stat().st_mtime < oldest:
                continue
            project, turns = past_copilot_chat(path)
        except OSError:
            continue
        if turns and max(turns) >= oldest:
            found[sid] = ("copilot", project, turns,
                          {"tokens": 0, "cost": 0, "costPartial": False, "detail": {}})

    def stamp(seconds):
        return datetime.fromtimestamp(seconds).isoformat(timespec="seconds")

    new = []
    with locked(SESSIONS):
        sessions = read_sessions()
        for sid, (tool, project, turns, totals) in found.items():
            if sid in sessions:  # recorded live: add only what was measured
                if tool == "claude":
                    sessions[sid].update(totals)
                continue
            sessions[sid] = {"started": stamp(min(turns)), "updated": stamp(max(turns)),
                             "project": project, "tool": tool, "turns": len(turns),
                             "limit": LIMIT, "repeats": 0, "handoff": "", "imported": True, **totals}
            new.append((tool, turns))
        save_json(SESSIONS, sessions)
    with locked(USAGE):
        usage = read_usage()
        for tool, turns in new:
            for seconds in turns:
                day = usage.setdefault("imported", {}).setdefault(stamp(seconds)[:10], {})
                day[tool] = day.get(tool, 0) + 1
        save_json(USAGE, usage)
    return len(found)


def read_usage():
    try:
        return json.loads(USAGE.read_text())
    except FileNotFoundError:
        return {"total": 0, "days": {}}


def add_usage(tool):
    """Add one turn and return (today's count, all-time count)."""
    with locked(USAGE):
        usage = read_usage()
        day = usage["days"].setdefault(f"{datetime.now():%Y-%m-%d}", {})
        day[tool] = day.get(tool, 0) + 1
        usage["total"] += 1
        save_json(USAGE, usage)
    return sum(day.values()), usage["total"]


def notify(text):
    wanted = SETTINGS.get("notifications", True) and os.environ.get("TURN_NOTIFY", "1") == "1"
    if sys.platform == "darwin" and wanted:
        try:
            subprocess.run(["osascript", "-e",
                            f'display notification "{text}" with title "TurnKeeper"'],
                           capture_output=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass


def check_usage(tool):
    """Return warning text, with a pop-up at the threshold and every 10 turns after."""
    try:
        today, total = add_usage(tool)
    except (OSError, ValueError, KeyError) as exc:
        return f"Usage count unavailable: {exc}"
    warnings = []
    for label, count, limit in (("today", today, DAILY_WARN), ("in total", total, TOTAL_WARN)):
        if limit > 0 and count >= limit:
            text = f"{count} turns {label} (warning level {limit})."
            warnings.append(text)
            if (count - limit) % 10 == 0:
                notify(text)
    return " ".join(warnings)


def show_usage():
    usage = read_usage()
    for date, tools in sorted(usage["days"].items())[-14:]:
        detail = ", ".join(f"{k} {v}" for k, v in sorted(tools.items()))
        print(f"{date}: {sum(tools.values())} ({detail})")
    print(f"Total: {usage['total']}")


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", str(root), *args],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.rstrip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def write_handoff(root, doc, summary, state, sid):
    text = summary.read_text(errors="replace").strip() if summary.exists() else ""
    prompts = "\n".join(f"{i}. {p}" for i, p in enumerate(state["prompts"], 1))
    parts = [
        "# Session handoff",
        f"Session `{sid}` · {state['turns']} turns · {datetime.now():%Y-%m-%d %H:%M}",
        "## Summary", text or "_Not written yet by the agent._",
        "## Prompts in this session",
        prompts or ("_None recorded._" if SAVE_PROMPTS else "_Prompt saving is off._"),
        "## Last agent reply", state.get("last_reply") or "_Not provided by this tool._",
        "## Uncommitted changes", "```\n" + (git(root, "status", "--short") or "none") + "\n```",
        "## Recent commits", "```\n" + (git(root, "log", "--oneline", "-5") or "none") + "\n```",
    ]
    doc.write_text(redact("\n\n".join(parts)) + "\n")


# Current install path, then the one used before the rename.
OURS = (".turnkeeper/turn_limit.py", ".agent-turns/turn_limit.py")


def setup(install):
    home = Path.home()
    script = home / ".turnkeeper" / "turn_limit.py"
    windows = os.name == "nt"
    command = 'python3 "$HOME/.turnkeeper/turn_limit.py"'
    if windows:  # PowerShell syntax; -X utf8 because the default encoding is not UTF-8
        command = f'& "{Path(sys.executable).as_posix()}" -X utf8 "{script.as_posix()}"'
    shell = {"shell": "powershell"} if windows else {}
    claude = home / ".claude" / "settings.json"
    copilot = home / ".copilot" / "hooks" / "turnkeeper.json"
    # Invalid JSON raises here, before anything is changed.
    settings = json.loads(claude.read_text()) if claude.exists() else {}
    before = json.dumps(settings, sort_keys=True)
    (home / ".copilot" / "hooks" / "turn-limit.json").unlink(missing_ok=True)  # old name
    old_usage = home / ".agent-turns" / "usage.json"
    if old_usage.exists() and not USAGE.exists():
        USAGE.parent.mkdir(exist_ok=True)
        USAGE.write_text(old_usage.read_text())

    hooks = settings.setdefault("hooks", {})
    for event in ["UserPromptSubmit", "Stop", "PreCompact"]:
        groups = []
        for group in hooks.get(event, []):
            others = [h for h in group.get("hooks", [])
                      if not any(m in h.get("command", "") for m in OURS)]
            if others:
                groups.append({**group, "hooks": others})
        if install:
            groups.append({"hooks": [{"type": "command", "command": command + " --claude", **shell}]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if not hooks:
        settings.pop("hooks")

    if install:
        script.parent.mkdir(exist_ok=True)
        if Path(__file__).resolve() != script.resolve():
            script.write_text(Path(__file__).read_text())
        copilot.parent.mkdir(parents=True, exist_ok=True)
        entry = {"type": "command", "command": command, **({"windows": command} if windows else {})}
        entries = {e: [entry]
                   for e in ["UserPromptSubmit", "PreToolUse", "Stop", "PreCompact"]}
        copilot.write_text(json.dumps({"version": 1, "hooks": entries}, indent=2) + "\n")
    else:
        copilot.unlink(missing_ok=True)

    if json.dumps(settings, sort_keys=True) != before:
        claude.parent.mkdir(exist_ok=True)
        if claude.exists():
            backup = claude.with_name(f"settings.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
            backup.write_text(claude.read_text())
            print("Backed up Claude settings to", backup)
        claude.write_text(json.dumps(settings, indent=2) + "\n")
    print("Installed for all projects." if install else
          "Hooks removed. Script and usage counts are still in ~/.turnkeeper.")


def main():
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        setup("--install" in sys.argv)
        return 0
    if "--import" in sys.argv:
        print(f"Imported {import_history()} past chats.")
        return 0
    if "--usage" in sys.argv:
        show_usage()
        return 0
    if "--report" in sys.argv:
        print(report())
        return 0
    if "--recommend" in sys.argv:
        print(json.dumps(recommend()))
        return 0
    data = json.load(sys.stdin)
    if SETTINGS.get("enabled", True) is False:
        return 0
    event = data.get("hook_event_name", "")
    # Copilot also reads .claude/settings.json. Its payload has a timestamp,
    # so skip the Claude copy there to avoid counting every turn twice.
    if "--claude" in sys.argv and "timestamp" in data:
        return 0

    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id", ""))) or "unknown"
    cwd = os.environ.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or os.getcwd()
    root = Path(git(cwd, "rev-parse", "--show-toplevel") or cwd)
    folder = root / ".handoffs"
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n")  # prompts stay out of git

    state_file = folder / f"{sid}.json"
    doc = folder / f"handoff-{sid}.md"
    summary = folder / f"summary-{sid}.md"
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        state = {}
    for key, empty in (("turns", 0), ("prompts", []), ("asked", False), ("last_reply", ""),
                       ("words", []), ("repeats", 0), ("tokens", 0), ("cost", 0.0),
                       ("unpriced", False), ("detail", {}), ("nudged", False), ("coached", ""),
                       ("contextWarned", False), ("coldSeen", 0), ("compacted", -1)):
        state.setdefault(key, empty)
    if not SAVE_PROMPTS:
        state.update(prompts=[], words=[], last_reply="")

    tool = "claude" if "--claude" in sys.argv else "copilot"
    if tool == "claude" and data.get("transcript_path"):
        try:
            (state["tokens"], state["cost"], state["unpriced"],
             state["detail"]) = transcript_usage(data["transcript_path"])
        except OSError:
            pass
    share, spent = budget_used(state)
    # After /compact the recorded context size is out of date until the next reply.
    if event == "PreCompact":
        state["compacted"] = state["detail"].get("lastReply", 0)
    fresh_size = state["detail"].get("lastReply", 0) != state["compacted"]
    context = state["detail"].get("context", 0) if fresh_size else 0

    code, out, extra = 0, {}, {}
    if event == "UserPromptSubmit":
        prompt = str(data.get("prompt", ""))
        if not prompt.startswith(MARK):
            clean = " ".join(redact(prompt).split())[:300]
            turns_over = 0 < LIMIT <= state["turns"]
            mark = hashed([prompt.strip().lower()])[0]
            last = state["detail"].get("lastReply", 0)
            # Slash commands such as /compact must always get through.
            cold = (cold_cache(state["detail"]) if CACHE_WARN and context and not turns_over
                    and share < 1 and not prompt.startswith("/") and state["coldSeen"] != last else None)
            if PROMPT_COACH and not turns_over and share < 1 and vague(prompt) and state["coached"] != mark:
                state["coached"] = mark
                print("TurnKeeper: this prompt is vague, so it was not counted. Say what to "
                      "change and where, or send it again unchanged to use it as is.", file=sys.stderr)
                code = 2
            elif cold is not None:
                state["coldSeen"] = last
                price = f", about ${cold:.2f} at list prices" if cold else ""
                print(f"TurnKeeper: the cache has expired, so this prompt rewrites {short(context)} "
                      f"tokens of context{price}. It was not sent or counted. Send it again to go "
                      "ahead, or start a new chat.", file=sys.stderr)
                code = 2
            elif share >= 1:
                extra = {"blocked": datetime.now().isoformat(), "blockReason": "budget"}
                print(f"Chat budget reached ({spent}). {next_step(sid, doc)}", file=sys.stderr)
                code = 2
            else:
                state["turns"] += 1
                over = 0 < LIMIT < state["turns"]
                if SAVE_PROMPTS:
                    state["prompts"].append(("(over limit) " if over else "") + clean)
                if over:
                    extra = {"blocked": datetime.now().isoformat(), "blockReason": "turns"}
                    print(f"Turn limit of {LIMIT} reached. {next_step(sid, doc)}", file=sys.stderr)
                    code = 2
                else:
                    extra = {"blocked": None}
                    repeat, topic = compare(state, redact(prompt))
                    state["repeats"] += repeat
                    messages = []
                    if state["turns"] == LIMIT:
                        messages.append(f"Last turn: the next prompt will be blocked. Handoff file: {doc}")
                    elif 0 < WARN <= state["turns"]:
                        messages.append(f"Turn {state['turns']} of {LIMIT or 'no limit'}. Handoff file: {doc}")
                    if CONTEXT_WARN <= 0 or context < CONTEXT_WARN:
                        state["contextWarned"] = False
                    elif not state["contextWarned"]:
                        state["contextWarned"] = True
                        messages.append(f"Context is {short(context)} tokens and is re-sent every "
                                        "turn. Run /compact or start a new chat.")
                    if share >= .8:
                        messages.append(f"Budget: {spent}.")
                    if topic and TOPIC_NUDGE and not state["nudged"]:
                        state["nudged"] = True
                        extra["nudge"] = datetime.now().isoformat()
                        messages.append("This looks like a new topic. A fresh chat would cost less.")
                    messages.append(check_usage(tool))
                    text = " ".join(m for m in messages if m)
                    if text:
                        out = {"systemMessage": text}
    elif event == "PreToolUse":
        if 0 < LIMIT < state["turns"]:
            reason = f"Turn limit of {LIMIT} reached. Tell the user to start a new session."
            out = {"permissionDecision": "deny", "permissionDecisionReason": reason,
                   "hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": reason}}
    elif event == "Stop":
        if SAVE_PROMPTS:
            state["last_reply"] = redact(str(data.get("last_assistant_message") or ""))[:3000]
        ask_at = min((n for n in (WARN, LIMIT) if n > 0), default=0)
        due = 0 < ask_at <= state["turns"] or share >= .8
        if due and not state["asked"] and not data.get("stop_hook_active"):
            state["asked"] = True
            reason = (f"{MARK} This session is at turn {state['turns']} of {LIMIT or 'no limit'}. "
                      f"Write a handoff summary to {summary} with these headings: Goal, "
                      "Done, Decisions and why, Open problems, Next steps, Key files. "
                      "Do not include passwords, keys or tokens. "
                      "Then tell the user to start a new session soon.")
            out = {"decision": "block", "reason": reason}

    if summary.exists():  # the agent wrote it, so it may quote a secret
        text = summary.read_text(errors="replace")
        if redact(text) != text:
            summary.write_text(redact(text))
    save_json(state_file, state)
    write_handoff(root, doc, summary, state, sid)
    if state["turns"] or extra:
        try:
            record(sid, root, tool, state, doc, **extra)
        except OSError as exc:
            print(f"TurnKeeper could not save chat totals: {exc}", file=sys.stderr)
    if out:
        print(json.dumps(out))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # a broken hook must not lock you out
        print(f"turn_limit hook error: {exc}", file=sys.stderr)
        sys.exit(1)
