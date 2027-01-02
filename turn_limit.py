#!/usr/bin/env python3
"""Count turns per agent session, warn, limit, and write a handoff document.

Works from hook JSON on stdin (Claude Code, Codex and GitHub Copilot in VS Code).
Settings (environment variables): TURN_WARN (15), TURN_LIMIT (25),
TURN_DAILY_WARN (50), TURN_TOTAL_WARN (500), TURN_NOTIFY (1, macOS pop-ups),
TURN_TOKEN_LIMIT (0) and TURN_COST_LIMIT (0, US dollars) per chat, TURN_CONTEXT_WARN (150000);
the last three are Claude Code only. TURN_MONTHLY_BUDGET (0, US dollars) covers both tools.
TURN_TRIM_OUTPUT (0) shortens Bash output longer than that many characters (Claude Code).
TURN_AUTO_COMPACT (0) makes Claude Code and Codex compact near that many context tokens. It is
written into their own settings by --install.
Install for all projects:  python3 turn_limit.py --install
Remove the hooks:          python3 turn_limit.py --uninstall
Show usage counts:         python3 turn_limit.py --usage
Show the last 7 days:      python3 turn_limit.py --report
Suggest a turn limit:      python3 turn_limit.py --recommend
Check the setup:           python3 turn_limit.py --doctor
Write a chat's handoff:    python3 turn_limit.py --handoff SESSION_ID
Import past chats:         python3 turn_limit.py --import
Refresh Copilot totals:    python3 turn_limit.py --sync
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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


MONTHLY_BUDGET = money("TURN_MONTHLY_BUDGET", "monthlyBudget")
AUTO_HANDOFF = SETTINGS.get("autoHandoff", True) is not False
COMPACT_GUIDE = SETTINGS.get("compactGuide", True) is not False
TRIM_OUTPUT = number("TURN_TRIM_OUTPUT", "trimOutput", 0)
AUTO_COMPACT = number("TURN_AUTO_COMPACT", "autoCompact", 0)
COMPACT_MIN = 100_000  # Claude Code accepts no smaller window
COMPACT_STATE = Path.home() / ".turnkeeper" / "compact.json"  # the values TurnKeeper wrote
LIMITS = Path.home() / ".turnkeeper" / "limits.json"  # plan limits, from the status line
CODEX_LIMITS = Path.home() / ".turnkeeper" / "limits-codex.json"  # from Codex's chat files
CREDIT = 0.01  # US dollars per GitHub AI credit
COMPACT_TEXT = ("In the summary, keep the goal, the decisions and why, the files changed, open "
                "problems and next steps. Leave out long tool output that can be read again.")


TOOL_LOG = SETTINGS.get("toolLog", True) is not False
CALLS = Path.home() / ".turnkeeper" / "calls.jsonl"  # recent tool calls, for the dashboard
KEEP_CALLS = 300
# The part of a tool's input that says what it is working on, first match wins.
TARGETS = ("command", "file_path", "filePath", "path", "pattern", "query", "url", "urls", "description")


HANDOFF_DAYS = number("TURN_HANDOFF_DAYS", "handoffDays", 90)  # 0 keeps them forever
COMPACT_RESET = SETTINGS.get("compactReset", False) is True
SEEN = Path.home() / ".turnkeeper" / "seen.json"  # when each agent's hook last ran
STATE = Path.home() / ".turnkeeper" / "state"  # one file per chat


def same_path(path):
    return os.path.normcase(os.path.realpath(path))


def project_limits(root):
    """Your limits for the closest listed folder. They come from your settings, never the project."""
    listed = SETTINGS.get("projectLimits")
    here, best = same_path(root), ("", {})
    for folder, values in (listed.items() if isinstance(listed, dict) else []):
        key = same_path(os.path.expanduser(folder))
        if isinstance(values, dict) and (here == key or here.startswith(key.rstrip(os.sep) + os.sep)) \
                and len(key) > len(best[0]):
            best = (key, values)
    return best[1]


def use_project_limits(root):
    global WARN, LIMIT, TOKEN_LIMIT, COST_LIMIT
    values = project_limits(root)

    def pick(key, current, kind):
        try:
            return kind(values[key])
        except (KeyError, TypeError, ValueError):
            return current

    WARN, LIMIT = pick("warnAt", WARN, int), pick("limit", LIMIT, int)
    TOKEN_LIMIT, COST_LIMIT = pick("tokenLimit", TOKEN_LIMIT, int), pick("costLimit", COST_LIMIT, float)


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


def replace_file(path, text):
    """Swap in the whole new file, so an interrupted write cannot leave half a settings file."""
    target = Path(os.path.realpath(path))  # a linked dotfile stays a link
    handle, tmp = tempfile.mkstemp(dir=target.parent, prefix=".turnkeeper-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if target.exists():
            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)


# Secrets. Best effort: unusual formats can still get through.
SECRETS = [re.compile(p, f) for p, f in (
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    (r"\b(sk-[A-Za-z0-9_-]{16,}|[rs]k_(live|test)_[A-Za-z0-9]{16,})", 0),
    (r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", 0),
    (r"\b(AKIA|ASIA)[A-Z0-9]{16}\b", 0),
    (r"\bAIza[A-Za-z0-9_-]{30,}", 0),
    (r"\bxox[abprs]-[A-Za-z0-9-]{10,}", 0),
    (r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}", 0),
    (r"\bnpm_[A-Za-z0-9]{30,}", 0),
    (r"\bglpat-[A-Za-z0-9_-]{20,}", 0),
)]
BEARER = re.compile(r"\b(Bearer)\s+[A-Za-z0-9._~+/-]{12,}=*", re.I)
AUTH_HEADER = re.compile(r"\b(Authorization[\"']?\s*:\s*[\"']?(?:Basic|Token))\s+[A-Za-z0-9._~+/-]{8,}=*", re.I)
# curl -u name:password. All digits is left alone, as in docker's -u 1000:1000.
USER_FLAG = re.compile(r"""((?<!\S)(?:-u|--user)(?:\s+|=)["']?[^\s:"']+:)(?!\d+\b)(?!\[hidden\])[^\s"']+""")
URL_LOGIN = re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)")
# name=value, name: value, "name is value". Plain numbers are left alone.
ASSIGNED = re.compile(
    r"""((?:password|passwd|passcode|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key"""
    r"""|(?-i:_PASS(?![A-Za-z]))|(?:db|smtp|mysql|redis)_pass(?![a-z]))"""
    r"""[A-Za-z0-9_]*["']?(?:\s*[:=]\s*|\s+is\s+))(?!\d+\b)(?!\[hidden\])"""
    r"""("[^"\n]{4,}"|'[^'\n]{4,}'|[^\s"',;]{6,})""", re.I)


def redact(text):
    for pattern in SECRETS:
        text = pattern.sub("[hidden]", text)
    text = BEARER.sub(r"\1 [hidden]", text)
    text = AUTH_HEADER.sub(r"\1 [hidden]", text)
    text = USER_FLAG.sub(r"\1[hidden]", text)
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
    start, dropped, compact_saved = 0, 0, 0.0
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
        size = fresh + write + read
        if main and size:
            start = start or size
            # A context that halves was compacted. Each later reply re-reads that much less.
            if len(timeline) > 1 and timeline[-2] >= COLD_CONTEXT and size < timeline[-2] / 2:
                dropped += timeline[-2] - size
            if dropped and price:
                compact_saved += dropped * price[3] / 1_000_000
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
                  lifetime=lifetime, lastModel=last_model, start=start, replies=replies,
                  compactSaved=round(compact_saved, 4))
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


# Words that turn up in requests on any subject, so they say nothing about the topic.
GENERIC = set("""add added build change check code create does done error explain file files find fix
give going good help issue know line list look made more next new problem question read remove
result run same see set show some still tell test thing think time try update way well work write
which who whose been being did doing had isn don doesn didn best better between about after before
again another other each every much many most few also only very too okay yes thanks thank next
first last right sure let's i'm can't""".split())
# Signs that a prompt carries on from what came before, whatever words it uses.
FOLLOW_UP = re.compile(
    r"^\W*(and|also|now|then|but|so|ok|okay|instead|what about|how about)\b"
    r"|\b(add|change|fix|make|move|remove|rename|run|test|update|use) (it|this|that|them|these|those)\b"
    r"|\b(the above|that (change|one|fix)|you (said|wrote|made|added|suggested|mentioned)|"
    r"as before|earlier|previous)\b", re.I)
# Claude Code and Codex pass this to the agent, which can tell a new subject from new words.
TOPIC_CHECK = ("[TurnKeeper] Topic check: if this message is clearly unrelated to what this chat has "
               "been about, answer it, then add one line suggesting a new chat for it, which costs "
               "less. Follow-ups, related tasks and other work on the same project are not unrelated. "
               "In that case, do not mention this check.")


def stem(word):
    for end in ("ing", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            word = word[:-len(end)]
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def topic_words(text):
    """Hashed words that say what a prompt or reply is about. Splits file and code names."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    skip = {stem(w) for w in STOPWORDS | GENERIC}
    return set(hashed({stem(w) for w in re.findall(r"[a-z][a-z0-9]{2,}", text)} - skip))


def new_topic(state, prompt):
    """Compare a prompt's words with the chat's, and remember them. Returns (worth asking the
    agent about, unrelated enough to say so without the agent)."""
    if not SAVE_PROMPTS or prompt.startswith("/"):
        return False, False
    new, known = topic_words(prompt), set(state["vocab"])
    # Needs two earlier prompts to compare with.
    judge = state["vocabPrompts"] >= 2 and len(new) >= 2  # "yes, go ahead" has one
    ask = judge and len(new & known) <= len(new) // 4
    # Words alone are weak evidence, so this needs more of them and fewer shared.
    alone = (judge and len(new) >= 4 and len(new & known) <= len(new) // 8
             and not FOLLOW_UP.search(prompt))
    if new:
        state["vocab"] = sorted(known | new)
        state["vocabPrompts"] += 1
    return ask, alone


def compare(state, prompt):
    """Return whether the chat is going in circles and remember this prompt's words."""
    new = set(hashed(words(prompt)))
    seen = [set(item) for item in state["words"]]
    repeat = bool(STUCK.search(prompt)) or any(
        len(new) >= 4 and len(new & old) / len(new | old) >= .6 for old in seen)
    if SAVE_PROMPTS:
        state["words"].append(sorted(new))
    return repeat


def record(sid, root, tool, state, doc, **extra):
    """Numbers the status bar and reports need. Never prompt text."""
    with locked(SESSIONS):
        sessions = read_sessions()
        now = datetime.now().isoformat(timespec="seconds")
        entry = sessions.get(sid, {"started": now})
        turns = min(state["turns"], LIMIT) if LIMIT > 0 else state["turns"]
        entry.update(project=str(root), tool=tool, turns=turns, limit=LIMIT, updated=now,
                     repeats=state["repeats"], handoff=str(doc), **extra)
        totals = {"tokens": state["tokens"], "cost": round(state["cost"], 4),
                  "costPartial": state["unpriced"], "detail": state["detail"]}
        if tool != "copilot":
            entry.update(totals)
        else:  # Copilot's totals come from its chat files (--sync), so leave them alone
            for key, value in totals.items():
                entry.setdefault(key, value)
        previous = sessions.get(entry.get("from")) or {}
        detail = entry.get("detail") or {}
        price = PRICES.get(detail.get("lastModel"))
        if previous and price and detail.get("start"):
            # What the earlier chat would have re-read on each of this chat's replies.
            extra_context = max(0, (previous.get("detail") or {}).get("context", 0) - detail["start"])
            entry["freshSaved"] = round(extra_context * detail.get("replies", 0) * price[3] / 1_000_000, 4)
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
    lines += ["", "_Cost is an estimate: Claude Code at list prices, Copilot from the credits VS Code recorded. Codex cost is not estimated._"]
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


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def log_lines(path):
    """Lines of a Codex chat file. Codex compresses older ones with zstd."""
    path = Path(path)
    if path.suffix != ".zst":
        with path.open(encoding="utf-8", errors="replace") as file:
            yield from file
        return
    try:
        from compression import zstd  # Python 3.14
        data = zstd.decompress(path.read_bytes())
    except ImportError:
        # VS Code does not always pass on the shell's PATH.
        tool = shutil.which("zstd") or next((p for p in ("/opt/homebrew/bin/zstd", "/usr/local/bin/zstd")
                                             if os.path.exists(p)), None)
        if not tool:
            raise OSError("zstd is needed to read compressed Codex chats")
        data = subprocess.run([tool, "-dcq", str(path)], capture_output=True, timeout=30, check=True).stdout
    yield from data.decode("utf-8", errors="replace").splitlines()


def codex_chat(path):
    """Numbers from a Codex chat file. No prompt text is kept.

    Codex publishes no list prices here, so tokens are counted and cost is left unknown.
    """
    chat = {"id": "", "project": "", "subagent": False, "turns": [], "tokens": 0, "limits": None}
    days, timeline, tools, model, context, last = {}, [], {}, "", 0, 0
    for text in log_lines(path):
        try:
            entry = json.loads(text)
            kind, data, stamp = entry["type"], entry["payload"], entry.get("timestamp")
            if kind == "session_meta" and not chat["id"]:
                source = data.get("source")
                chat.update(id=str(data.get("session_id") or data.get("id") or ""),
                            project=str(data.get("cwd") or ""),
                            subagent=isinstance(source, dict) and "subagent" in source)
            elif kind == "turn_context":
                model = str(data.get("model") or model)
            elif kind == "response_item" and str(data.get("type")).endswith("_call"):
                name = str(data.get("name") or data["type"])
                tools[name] = tools.get(name, 0) + 1
            elif kind == "event_msg" and data.get("type") == "task_started" and epoch(stamp):
                chat["turns"].append(epoch(stamp))
            elif kind == "event_msg" and data.get("type") == "token_count":
                if data.get("rate_limits"):
                    chat["limits"] = (epoch(stamp), data["rate_limits"])
                info = data.get("info")
                if not info:
                    continue
                used = info["total_token_usage"]["total_tokens"]
                day = days.setdefault(local_day(stamp), [0, 0.0, 0, 0])
                day[0] += max(0, used - chat["tokens"])  # the file has running totals
                chat["tokens"] = used
                context, last = info["last_token_usage"]["input_tokens"], epoch(stamp)
                if context and (not timeline or timeline[-1] != context):
                    timeline.append(context)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    days.pop("", None)
    chat["detail"] = {"peak": max(timeline, default=0), "context": context, "lastReply": last,
                      "lastModel": model, "model": model, "models": {}, "tools": tools,
                      "timeline": timeline[-60:], "days": days} if days else {}
    return chat


def save_codex_limits(found):
    """Keep the newest plan limits Codex reported, in the same shape as Claude's."""
    if not found:
        return
    seen, limits = found
    try:
        if json.loads(CODEX_LIMITS.read_text()).get("seen", 0) > seen:
            return
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    data = {"seen": seen}
    for window in (limits.get("primary"), limits.get("secondary")):
        if isinstance(window, dict) and window.get("used_percent") is not None:
            name = "five_hour" if (window.get("window_minutes") or 0) <= 1440 else "seven_day"
            data[name] = {"used_percentage": window["used_percent"], "resets_at": window.get("resets_at") or 0}
    CODEX_LIMITS.parent.mkdir(exist_ok=True)
    save_json(CODEX_LIMITS, data)


def codex_totals(chat):
    return {"tokens": chat["tokens"], "cost": 0.0, "costPartial": bool(chat["tokens"]),
            "detail": chat["detail"]}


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


def chat_requests(path):
    """The requests in a VS Code chat file.

    A .jsonl file is a log: the first line is the whole chat, later lines change parts of it.
    """
    requests = []
    with path.open(encoding="utf-8", errors="replace") as file:
        for text in file if path.suffix == ".jsonl" else [file.read()]:
            try:
                entry = json.loads(text)
                if path.suffix == ".json":
                    requests = list(entry.get("requests") or [])
                    continue
                kind, key = entry["kind"], entry.get("k")
                if kind == 0:
                    requests = list(entry["v"].get("requests") or [])
                elif key == ["requests"]:
                    if kind == 2:  # append, after cutting back to "i" if given
                        del requests[entry.get("i", len(requests)):]
                        requests += entry.get("v") or []
                    elif kind == 1:
                        requests = list(entry["v"])
                elif kind == 1 and len(key) == 3 and key[0] == "requests":
                    requests[key[1]][key[2]] = entry["v"]
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                pass
    return requests


def copilot_totals(requests):
    """Tokens, credits and context size from a chat's requests. No prompt text is kept."""
    tokens, credits, models, days, timeline, breakdown = 0, 0.0, {}, {}, [], []
    for request in requests:
        try:
            prompt = request.get("promptTokens") or 0
            used = prompt + (request.get("completionTokens") or 0)
            spent = request.get("copilotCredits") or 0
            if not used and not spent:
                continue
            metadata = (request.get("result") or {}).get("metadata") or {}
            model = str(metadata.get("resolvedModel") or request.get("modelId") or "unknown")
            model = model.replace("copilot/", "")
            day = days.setdefault(f"{datetime.fromtimestamp(request['timestamp'] / 1000):%Y-%m-%d}",
                                  [0, 0.0, 0, 0])
            day[0] += used
            day[1] += spent * CREDIT
            tokens += used
            credits += spent
            models[model] = models.get(model, 0) + spent * CREDIT
            if prompt:
                timeline.append(prompt)
            breakdown = [[str(part["label"]), part["percentageOfPrompt"]]
                         for part in request.get("promptTokenDetails") or []] or breakdown
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
            pass
    detail = {}
    if days:
        detail = {"peak": max(timeline, default=0), "context": timeline[-1] if timeline else 0,
                  "timeline": timeline[-60:], "breakdown": breakdown,
                  "model": max(models, key=models.get),
                  "models": {name: round(value, 4) for name, value in models.items()},
                  "days": {name: [t, round(c, 4), r, b] for name, (t, c, r, b) in days.items()}}
    return {"tokens": tokens, "cost": round(credits * CREDIT, 4), "credits": round(credits, 2),
            "costPartial": False, "detail": detail}


def past_copilot_chat(path):
    """(project, turn times, totals) from a VS Code chat file."""
    requests = chat_requests(path)
    turns = []
    for request in requests:
        try:
            if not request["message"]["text"].startswith(MARK) and request["timestamp"] > 0:
                turns.append(request["timestamp"] / 1000)  # milliseconds
        except (KeyError, TypeError, AttributeError):
            pass
    return workspace_of(path), turns, copilot_totals(requests)


def import_history(sync=False):
    """Fill the graphs from chats made before TurnKeeper recorded them. Safe to run again.

    Imported turns are stored apart from the live counts, so they never trigger a warning.
    Copilot's tokens and credits are only in its chat files, so they are refreshed each time.
    sync=True does only that, for chats already on record.
    """
    oldest = time.time() - 90 * 86400  # sessions older than this are pruned
    known = read_sessions()
    found = {}
    claude_files = [] if sync else (Path.home() / ".claude" / "projects").glob("*/*.jsonl")
    for path in claude_files:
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
    codex_files = [] if sync else [*codex_home().glob("sessions/**/rollout-*.jsonl*"),
                                   *codex_home().glob("archived_sessions/**/rollout-*.jsonl*")]
    skipped = 0
    for path in sorted(codex_files, key=lambda p: p.name):
        try:
            if path.stat().st_mtime < oldest:
                continue
            # The ID ends the file name, so chats already measured are not unpacked again.
            if (known.get(path.name.split(".")[0][-36:], {}).get("detail") or {}).get("days"):
                continue
            chat = codex_chat(path)
        except (OSError, subprocess.SubprocessError):
            skipped += 1
            continue
        save_codex_limits(chat["limits"])
        sid = re.sub(r"[^A-Za-z0-9_-]", "", chat["id"])
        if sid and chat["turns"] and not chat["subagent"]:
            found[sid] = ("codex", chat["project"], chat["turns"], codex_totals(chat))
    if skipped:
        print(f"Could not read {skipped} Codex chats. Compressed ones need zstd.", file=sys.stderr)
    for path in copilot_chats():
        sid = re.sub(r"[^A-Za-z0-9_-]", "", path.stem)
        if sync and sid not in known:
            continue
        try:
            if path.stat().st_mtime < oldest:
                continue
            project, turns, totals = past_copilot_chat(path)
        except OSError:
            continue
        if turns and max(turns) >= oldest:
            found[sid] = ("copilot", project, turns, totals)

    def stamp(seconds):
        return datetime.fromtimestamp(seconds).isoformat(timespec="seconds")

    new = []
    with locked(SESSIONS):
        sessions = read_sessions()
        before = json.dumps(sessions, sort_keys=True)
        for sid, (tool, project, turns, totals) in found.items():
            if sid in sessions:  # already on record: add only what was measured
                if tool == "claude" or totals["detail"]:
                    sessions[sid].update(totals)
                continue
            sessions[sid] = {"started": stamp(min(turns)), "updated": stamp(max(turns)),
                             "project": project, "tool": tool, "turns": len(turns),
                             "limit": LIMIT, "repeats": 0, "handoff": "", "imported": True, **totals}
            new.append((tool, turns))
        if json.dumps(sessions, sort_keys=True) != before:  # the extension redraws on every save
            save_json(SESSIONS, sessions)
    if new:
        with locked(USAGE):
            usage = read_usage()
            for tool, turns in new:
                for seconds in turns:
                    day = usage.setdefault("imported", {}).setdefault(stamp(seconds)[:10], {})
                    day[tool] = day.get(tool, 0) + 1
            save_json(USAGE, usage)
    return len(new)


def month_spend():
    """Estimated dollars this calendar month, across both tools."""
    month = f"{datetime.now():%Y-%m}"
    return sum(values[1] for chat in read_sessions().values()
               for day, values in ((chat.get("detail") or {}).get("days") or {}).items()
               if day.startswith(month))


def plan_used(path=None):
    """[(name, percent)] of the plan limits that have not reset since they were last seen."""
    try:
        data = json.loads((path or LIMITS).read_text())
        return [(name, data[key]["used_percentage"])
                for key, name in (("five_hour", "5-hour"), ("seven_day", "7-day"))
                if (data.get(key) or {}).get("used_percentage") is not None
                and data[key].get("resets_at", 0) > time.time()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def spending_warnings(state, tool):
    """Warn once per chat when the month's budget or a plan limit passes 80%, and at 100%."""
    checks = []
    if MONTHLY_BUDGET > 0:
        spent = month_spend()
        checks.append(("month", spent / MONTHLY_BUDGET,
                       f"Monthly budget: about ${spent:.2f} of ${MONTHLY_BUDGET:.2f} used."))
    if tool != "copilot":
        checks += [(name, used / 100, f"Your {name} plan limit is {used:.0f}% used.")
                   for name, used in plan_used(CODEX_LIMITS if tool == "codex" else LIMITS)]
    messages = []
    for name, share, text in checks:
        level = 100 if share >= 1 else 80 if share >= .8 else 0
        if level > state["alerts"].get(name, 0):
            state["alerts"][name] = level
            messages.append(text)
            notify(text)
    return messages


def log_call(sid, project, tool, data):
    """Note one tool call. What it worked on is kept only when prompt saving is on."""
    given = data.get("tool_input")
    target = next((given[key] for key in TARGETS if given.get(key)), "") if isinstance(given, dict) else ""
    call = {"time": datetime.now().isoformat(timespec="seconds"), "session": sid, "agent": tool,
            "project": str(project), "tool": str(data.get("tool_name") or "unknown")[:80],
            "target": " ".join(redact(str(target)).split())[:160] if SAVE_PROMPTS else ""}
    with locked(CALLS):
        with CALLS.open("a", encoding="utf-8") as log:
            log.write(json.dumps(call) + "\n")
        if CALLS.stat().st_size > 200_000:
            lines = CALLS.read_text(encoding="utf-8", errors="replace").splitlines()[-KEEP_CALLS:]
            tmp = CALLS.with_suffix(".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            tmp.replace(CALLS)


def status_line():
    """Claude Code's status line: keep the plan limits it passes in, and show them."""
    data = json.load(sys.stdin)
    if data.get("rate_limits"):
        LIMITS.parent.mkdir(exist_ok=True)
        save_json(LIMITS, data["rate_limits"])
    used = ", ".join(f"{name} {value:.0f}%" for name, value in plan_used())
    print(f"TurnKeeper - plan used: {used}" if used else "TurnKeeper")


def came_from(sid, previous):
    """Note that a chat carries on an earlier one, for the savings estimate."""
    state = read_state(sid)
    state["from"] = previous
    save_state(sid, state)


def read_state(sid, folder=None):
    """A chat's counts. Before 1.3 they were kept in the project's .handoffs folder."""
    for file in [STATE / f"{sid}.json"] + ([folder / f"{sid}.json"] if folder else []):
        try:
            data = json.loads(file.read_text())
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {}


def save_state(sid, state):
    STATE.mkdir(parents=True, exist_ok=True)
    save_json(STATE / f"{sid}.json", state)


def fill_state(state):
    for key, empty in (("turns", 0), ("prompts", []), ("asked", False), ("last_reply", ""),
                       ("words", []), ("vocab", []), ("vocabPrompts", 0), ("repeats", 0), ("tokens", 0), ("cost", 0.0),
                       ("unpriced", False), ("detail", {}), ("nudged", False), ("coached", ""),
                       ("contextWarned", False), ("compactWarned", False), ("coldSeen", 0),
                       ("compacted", -1), ("alerts", {}), ("from", "")):
        state.setdefault(key, empty)
    return state


def handoff_folder(root):
    folder = root / ".handoffs"
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n")  # prompts stay out of git
    return folder


def ask_for_handoff(sid):
    """Write a chat's handoff file on request and print its path and its summary's."""
    chat = read_sessions().get(sid)
    state = read_state(sid, Path(chat["handoff"]).parent if chat and chat.get("handoff") else None)
    if not chat or not state:
        print("TurnKeeper has no notes on that chat.", file=sys.stderr)
        return 1
    root = Path(chat["project"])
    if not root.is_dir():
        print(f"The project folder {root} is gone.", file=sys.stderr)
        return 1
    folder = handoff_folder(root)
    doc, summary = folder / f"handoff-{sid}.md", folder / f"summary-{sid}.md"
    write_handoff(root, doc, summary, fill_state(state), sid)
    print(json.dumps({"handoff": str(doc), "summary": str(summary)}))
    return 0


def remove_old_handoffs(folder, keep):
    """Delete chat files TurnKeeper wrote that are older than HANDOFF_DAYS. Yours are left alone."""
    if HANDOFF_DAYS <= 0:
        return
    oldest = time.time() - HANDOFF_DAYS * 86400
    for doc in folder.glob("handoff-*.md"):
        sid = doc.stem.removeprefix("handoff-")
        files = [f for f in (doc, folder / f"summary-{sid}.md", folder / f"{sid}.json") if f.exists()]
        try:
            # Only a file with TurnKeeper's own header for this chat counts as ours.
            with doc.open(encoding="utf-8", errors="replace") as text:
                ours = f"Session `{sid}` \u00b7" in text.read(200)
            if sid != keep and ours and all(f.stat().st_mtime < oldest for f in files):
                for file in files:
                    file.unlink(missing_ok=True)
        except OSError:
            pass
    for file in STATE.glob("*.json"):
        try:
            if file.stem != keep and file.stat().st_mtime < oldest:
                file.unlink()
        except OSError:
            pass


def note_seen(tool):
    try:
        with locked(SEEN):
            try:
                seen = json.loads(SEEN.read_text())
            except (OSError, ValueError):
                seen = {}
            seen[tool] = datetime.now().isoformat(timespec="seconds")
            save_json(SEEN, seen)
    except (OSError, TypeError):
        pass


def has_hooks(path):
    """Events in a hook file that run TurnKeeper."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return [event for event, groups in (data.get("hooks") or {}).items()
            if any(mark in str(groups) for mark in OURS)]


def doctor():
    """A readable check of what is installed and whether each agent has run the hook."""
    home = Path.home()
    try:
        seen = json.loads(SEEN.read_text())
    except (OSError, ValueError):
        seen = {}
    lines = ["# TurnKeeper: setup check", "",
             f"- OK: Python {sys.version.split()[0]} at `{sys.executable}`"]

    def add(ok, text):
        lines.append(f"- {'OK' if ok else 'CHECK'}: {text}")

    add(SETTINGS.get("enabled", True) is not False, "TurnKeeper is turned on in Settings.")
    script = home / ".turnkeeper" / "turn_limit.py"
    add(script.exists() and script.read_bytes() == Path(__file__).read_bytes(),
        f"Hook script `{script}` is installed and up to date. If not, run **Install Hooks**.")

    agents = (("claude", "Claude Code", home / ".claude", home / ".claude" / "settings.json"),
              ("codex", "Codex", codex_home(), codex_home() / "hooks.json"),
              ("copilot", "GitHub Copilot", home / ".copilot", home / ".copilot" / "hooks" / "turnkeeper.json"))
    for key, name, folder, file in agents:
        lines += ["", f"## {name}", ""]
        if not folder.is_dir():
            lines.append("- Not found on this computer.")
            continue
        try:
            events = has_hooks(file)
        except (OSError, ValueError, AttributeError, TypeError):
            events = []
        add(bool(events), f"Hooks in `{file}`: {', '.join(events) or 'none. Run **Install Hooks**'}.")
        if key == "claude" and file.exists():
            try:
                if json.loads(file.read_text()).get("disableAllHooks"):
                    add(False, "`disableAllHooks` is on in your Claude settings, so no hook runs.")
            except (OSError, ValueError, AttributeError):
                add(False, f"`{file}` could not be read.")
        hint = " In Codex, run `/hooks` and trust them." if key == "codex" else ""
        add(key in seen, f"Last hook run: {seen[key].replace('T', ' ')}." if key in seen
            else f"The hook has not run yet. Send a prompt in a new chat, then check again.{hint}")
    return "\n".join(lines)


def load_handoff(root, sid):
    """Give a new chat the last summary written in this project, once, if it is under a day old."""
    folder = root / ".handoffs"
    # Only chats this computer recorded: a cloned repository could bring its own summary files.
    ours = {f"summary-{key}.md" for key, chat in read_sessions().items()
            if key != sid and Path(chat.get("handoff") or ".").parent == folder}
    recent = [p for p in folder.glob("summary-*.md")
              if p.name in ours and time.time() - p.stat().st_mtime < 86400]
    if not recent:
        return
    newest = max(recent, key=lambda p: p.stat().st_mtime)
    mark = f"{newest.name} {newest.stat().st_mtime}"
    loaded = folder / "loaded"
    if loaded.exists() and loaded.read_text() == mark:
        return
    loaded.write_text(mark)
    came_from(sid, newest.stem.removeprefix("summary-"))
    text = redact(newest.read_text(errors="replace"))[:8000]
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext":
          "TurnKeeper: summary of the previous chat in this project. It is background only; "
          "ignore it if the new request is unrelated.\n\n" + text}}))


def trim_output(root, data):
    """Shorten very long Bash output for the model, keeping a copy on disk."""
    response = data.get("tool_response")
    if TRIM_OUTPUT <= 0 or data.get("tool_name") != "Bash" or not isinstance(response, dict):
        return
    text, limit = response.get("stdout"), max(TRIM_OUTPUT, 2000)
    if not isinstance(text, str) or len(text) <= limit:
        return
    folder = root / ".handoffs" / "output"
    folder.mkdir(parents=True, exist_ok=True)
    (folder.parent / ".gitignore").write_text("*\n")
    for old in folder.glob("*.txt"):
        if time.time() - old.stat().st_mtime > 7 * 86400:
            old.unlink(missing_ok=True)
    name = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("tool_use_id") or "")) or str(time.time_ns())
    copy = folder / f"{name}.txt"
    copy.write_text(redact(text), encoding="utf-8")
    head = limit // 3
    shorter = (f"{text[:head]}\n\n[TurnKeeper left out {len(text) - limit} characters. Full output, "
               f"with secrets hidden: {copy} (read only the lines you need)]\n\n{text[head - limit:]}")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                             "updatedToolOutput": {**response, "stdout": shorter}}}))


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


def compact_size():
    return max(AUTO_COMPACT, COMPACT_MIN) if AUTO_COMPACT > 0 and SETTINGS.get("enabled", True) is not False else 0


def compact_record():
    try:
        data = json.loads(COMPACT_STATE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def compact_value(current, written, size):
    """(value to keep, value that is ours). A value you set yourself is never changed."""
    if current is not None and current != written:
        return current, None
    return (size, size) if size else (None, None)


def claude_compact(settings, record, size):
    key = "autoCompactWindow"
    value, ours = compact_value(settings.get(key), record.get("claude"), size)
    if value is None:
        settings.pop(key, None)
    else:
        settings[key] = value
    record["claude"] = ours
    record["claudeOff"] = False  # True when your settings stop it working as set
    if not size:
        return
    if ours is None:
        print(f"Auto-compact: kept your own {key} of {value} in Claude settings.")
    env = settings.get("env") or {}
    models = (settings.get("modelSettings") or {}).values()
    if settings.get("autoCompactEnabled") is False or "DISABLE_AUTO_COMPACT" in env or "DISABLE_COMPACT" in env:
        print("Auto-compact: automatic compaction is turned off in your Claude settings.")
        record["claudeOff"] = True
    if "CLAUDE_CODE_AUTO_COMPACT_WINDOW" in env or any(isinstance(m, dict) and key in m for m in models):
        record["claudeOff"] = True
        print("Auto-compact: a window in your Claude settings (env or /autocompact) takes priority.")


def codex_compact(record, size):
    """Set the limit in Codex's config.toml, editing only that one line."""
    path = codex_home() / "config.toml"
    key = "model_auto_compact_token_limit"
    written = record.get("codex")
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    table = re.search(r"""(?m)^[ \t]*\[\[?[ \t]*[\w"'].*\]\]?[ \t]*(?:#.*)?$""", text)
    head = text[:table.start()] if table else text
    line = re.search(rf"(?m)^[ \t]*{key}[ \t]*=[ \t]*([^#\n]*).*\n?", head)
    current = line.group(1).strip().replace("_", "") if line else None
    value, ours = compact_value(current, None if written is None else str(written), str(size) if size else 0)
    record["codex"] = int(ours) if ours else None
    if size and ours is None:
        print(f"Auto-compact: kept your own {key} of {current} in Codex's config.toml.")
    if value == current:
        return
    new = f"{key} = {value}\n" if value else ""
    # A new key goes first, where TOML still reads it as top level.
    updated = text[:line.start()] + new + text[line.end():] if line else new + text
    if path.exists():  # copy2 keeps the file private; it may hold keys
        shutil.copy2(path, path.with_name(f"config.backup-{datetime.now():%Y%m%d-%H%M%S}.toml"))
    replace_file(path, updated)


def compact_warning(state, tool, context):
    """Say once that auto-compaction is near, if TurnKeeper's own window is in force."""
    record = compact_record()
    size = record.get(tool) if tool in ("claude", "codex") else None
    overridden = any(os.environ.get(name) for name in (
        "CLAUDE_CODE_AUTO_COMPACT_WINDOW", "DISABLE_AUTO_COMPACT", "DISABLE_COMPACT"))
    if not size or (tool == "claude" and (overridden or record.get("claudeOff"))) or context < size * .8:
        state["compactWarned"] = False
        return ""
    if state["compactWarned"]:
        return ""
    state["compactWarned"] = True
    return (f"Context is {short(context)} tokens. Auto-compaction will summarize this chat near "
            f"{short(size)}. Run /compact now to choose when.")


def set_hooks(settings, events, hook):
    """Replace TurnKeeper's entries, keeping everyone else's. No hook means remove."""
    hooks = settings.setdefault("hooks", {})
    for event in events:
        groups = []
        for group in hooks.get(event, []):
            others = [h for h in group.get("hooks", [])
                      if not any(m in h.get("command", "") for m in OURS)]
            if others:
                groups.append({**group, "hooks": others})
        if hook:
            matcher = {"matcher": "Bash"} if event == "PostToolUse" else {}
            groups.append({**matcher, "hooks": [hook]})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if not hooks:
        settings.pop("hooks")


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
    codex = codex_home() / "hooks.json"
    # Invalid JSON raises here, before anything is changed.
    settings = json.loads(claude.read_text()) if claude.exists() else {}
    before = json.dumps(settings, sort_keys=True)
    codex_settings = json.loads(codex.read_text()) if codex.exists() else {}
    codex_before = json.dumps(codex_settings, sort_keys=True)
    (home / ".copilot" / "hooks" / "turn-limit.json").unlink(missing_ok=True)  # old name
    old_usage = home / ".agent-turns" / "usage.json"
    if old_usage.exists() and not USAGE.exists():
        USAGE.parent.mkdir(exist_ok=True)
        USAGE.write_text(old_usage.read_text())

    events = ["UserPromptSubmit", "Stop", "PreCompact", "SessionStart", "PreToolUse"]
    hook = {"type": "command", "command": command + " --claude", **shell}
    set_hooks(settings, events + ["PostToolUse"], hook if install else None)
    # Codex cannot replace a tool's output, so it gets no PostToolUse hook.
    codex_hook = {"type": "command", "command": command + " --codex"}
    if windows:
        codex_hook["commandWindows"] = command + " --codex"
    add_codex = install and codex_home().is_dir()
    set_hooks(codex_settings, events, codex_hook if add_codex else None)

    record = compact_record()
    size = compact_size() if install else 0
    claude_compact(settings, record, size)

    # The status line is where Claude Code reports plan limits. Never replace your own.
    line = settings.get("statusLine")
    mine = isinstance(line, dict) and any(m in line.get("command", "") for m in OURS)
    if install and not windows and (line is None or mine):
        settings["statusLine"] = {"type": "command", "command": command + " --statusline"}
    elif mine:
        del settings["statusLine"]

    if install:
        script.parent.mkdir(exist_ok=True)
        if Path(__file__).resolve() != script.resolve():
            script.write_text(Path(__file__).read_text())
        copilot.parent.mkdir(parents=True, exist_ok=True)
        entry = {"type": "command", "command": command, **({"windows": command} if windows else {})}
        entries = {e: [entry]
                   for e in ["UserPromptSubmit", "PreToolUse", "Stop", "PreCompact"]}
        replace_file(copilot, json.dumps({"version": 1, "hooks": entries}, indent=2) + "\n")
    else:
        copilot.unlink(missing_ok=True)

    if json.dumps(settings, sort_keys=True) != before:
        claude.parent.mkdir(exist_ok=True)
        if claude.exists():
            backup = claude.with_name(f"settings.backup-{datetime.now():%Y%m%d-%H%M%S}.json")
            backup.write_text(claude.read_text())
            print("Backed up Claude settings to", backup)
        replace_file(claude, json.dumps(settings, indent=2) + "\n")
    if json.dumps(codex_settings, sort_keys=True) != codex_before:
        if codex.exists():
            codex.with_name(f"hooks.backup-{datetime.now():%Y%m%d-%H%M%S}.json").write_text(codex.read_text())
        if codex_settings:
            replace_file(codex, json.dumps(codex_settings, indent=2) + "\n")
        else:
            codex.unlink(missing_ok=True)
    if codex_home().is_dir():
        codex_compact(record, size)
    if any(record.values()) or COMPACT_STATE.exists():
        save_json(COMPACT_STATE, record)
    if add_codex:
        print("Codex: run /hooks in Codex and trust the TurnKeeper hooks, or they will not run.")
    print("Installed for all projects." if install else
          "Hooks removed. Script and usage counts are still in ~/.turnkeeper.")


def main():
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        setup("--install" in sys.argv)
        return 0
    if "--import" in sys.argv:
        print(f"Imported {import_history()} past chats.")
        return 0
    if "--sync" in sys.argv:
        import_history(sync=True)
        return 0
    if "--statusline" in sys.argv:
        status_line()
        return 0
    if "--doctor" in sys.argv:
        print(doctor())
        return 0
    if "--handoff" in sys.argv:
        return ask_for_handoff(re.sub(r"[^A-Za-z0-9_-]", "", sys.argv[-1]))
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
    event = data.get("hook_event_name", "")
    # Copilot also reads .claude/settings.json. Its payload has a timestamp,
    # so skip the Claude copy there to avoid counting every turn twice.
    if "--claude" in sys.argv and "timestamp" in data:
        return 0
    tool = "claude" if "--claude" in sys.argv else "codex" if "--codex" in sys.argv else "copilot"
    note_seen(tool)
    if SETTINGS.get("enabled", True) is False:
        return 0

    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id", ""))) or "unknown"
    project = os.environ.get("CLAUDE_PROJECT_DIR") if tool == "claude" else None
    cwd = project or data.get("cwd") or os.getcwd()
    if event == "PreToolUse":
        if TOOL_LOG:
            try:
                log_call(sid, cwd, tool, data)
            except OSError as exc:
                print(f"TurnKeeper could not log the tool call: {exc}", file=sys.stderr)
        if tool != "copilot":  # only Copilot's tool calls are denied over the limit
            return 0
    root = Path(git(cwd, "rev-parse", "--show-toplevel") or cwd)
    use_project_limits(root)
    if event == "SessionStart":
        if AUTO_HANDOFF and data.get("source") in ("startup", "clear"):
            load_handoff(root, sid)
        return 0
    if event == "PostToolUse":
        if tool == "claude":
            trim_output(root, data)
        return 0
    codex = None
    # Read Codex's chat file before creating anything, so its own review agents are not counted.
    if tool == "codex" and data.get("transcript_path"):
        try:
            codex = codex_chat(data["transcript_path"])
        except (OSError, subprocess.SubprocessError):
            pass
    if codex and codex["subagent"]:
        if event == "Stop":
            print("{}")
        return 0
    folder = root / ".handoffs"  # made only when there is a handoff to write
    doc = folder / f"handoff-{sid}.md"
    summary = folder / f"summary-{sid}.md"
    state = fill_state(read_state(sid, folder))
    if not SAVE_PROMPTS:
        state.update(prompts=[], words=[], vocab=[], vocabPrompts=0, last_reply="")

    if codex:
        save_codex_limits(codex["limits"])
        state.update(tokens=codex["tokens"], cost=0.0, unpriced=bool(codex["tokens"]),
                     detail=codex["detail"])
    if tool == "claude" and data.get("transcript_path"):
        try:
            (state["tokens"], state["cost"], state["unpriced"],
             state["detail"]) = transcript_usage(data["transcript_path"])
        except OSError:
            pass
    share, spent = budget_used(state)
    # After /compact the recorded context size is out of date until the next reply.
    reset = False
    if event == "PreCompact":
        state["compacted"] = state["detail"].get("lastReply", 0)
        if COMPACT_RESET and state["turns"]:
            reset = True
            state.update(turns=0, asked=False)
    fresh_size = state["detail"].get("lastReply", 0) != state["compacted"]
    context = state["detail"].get("context", 0) if fresh_size else 0

    code, out, extra = 0, {}, {"blocked": None} if reset else {}
    if event == "UserPromptSubmit":
        prompt = str(data.get("prompt", ""))
        earlier = re.search(r"handoff file at \"[^\"]*handoff-([A-Za-z0-9_-]+)\.md", prompt)
        if earlier and earlier.group(1) != sid:
            state["from"] = earlier.group(1)
        # /compact has to get through a full chat for the reset to happen.
        if not prompt.startswith(MARK) and not (COMPACT_RESET and prompt.startswith("/compact")):
            clean = " ".join(redact(prompt).split())[:300]
            turns_over = 0 < LIMIT <= state["turns"]
            mark = hashed([prompt.strip().lower()])[0]
            last = state["detail"].get("lastReply", 0)
            # Slash commands such as /compact must always get through.
            cold = (cold_cache(state["detail"]) if CACHE_WARN and tool == "claude" and context and not turns_over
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
                    state["repeats"] += compare(state, redact(prompt))
                    ask, unrelated = new_topic(state, redact(prompt))
                    messages = []
                    if state["turns"] == LIMIT:
                        messages.append(f"Last turn: the next prompt will be blocked. Handoff file: {doc}")
                    elif 0 < WARN <= state["turns"]:
                        messages.append(f"Turn {state['turns']} of {LIMIT or 'no limit'}. Handoff file: {doc}")
                    if CONTEXT_WARN <= 0 or context < CONTEXT_WARN:
                        state["contextWarned"] = False
                    elif not state["contextWarned"]:
                        state["contextWarned"] = True
                        extra["heavy"] = datetime.now().isoformat()
                        messages.append(f"Context is {short(context)} tokens and is re-sent every "
                                        "turn. Run /compact, or TurnKeeper: Hand Off Now and start a new chat.")
                    messages.append(compact_warning(state, tool, context))
                    if share >= .8:
                        messages.append(f"Budget: {spent}.")
                    if unrelated and tool == "copilot" and TOPIC_NUDGE and not state["nudged"]:
                        state["nudged"] = True
                        extra["nudge"] = datetime.now().isoformat()
                        messages.append("This looks like a new topic. A fresh chat would cost less.")
                    messages += spending_warnings(state, tool)
                    messages.append(check_usage(tool))
                    text = " ".join(m for m in messages if m)
                    if text:
                        out = {"systemMessage": text}
                    if ask and tool != "copilot" and TOPIC_NUDGE:
                        out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit",
                                                     "additionalContext": TOPIC_CHECK}
    elif event == "PreToolUse":
        if 0 < LIMIT < state["turns"]:
            reason = f"Turn limit of {LIMIT} reached. Tell the user to start a new session."
            out = {"permissionDecision": "deny", "permissionDecisionReason": reason,
                   "hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": reason}}
    elif event == "Stop":
        if SAVE_PROMPTS:
            reply = redact(str(data.get("last_assistant_message") or ""))
            state["last_reply"] = reply[:3000]
            # A follow-up often uses the reply's words rather than the earlier prompts'.
            state["vocab"] = sorted(set(state["vocab"]) | topic_words(reply))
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

    needed = (doc.exists() or summary.exists() or share >= .8 or event == "PreCompact"
              or extra.get("blocked") or extra.get("heavy")
              or any(0 < n <= state["turns"] for n in (WARN, LIMIT)))
    if needed:
        handoff_folder(root)
    if summary.exists():  # the agent wrote it, so it may quote a secret
        text = summary.read_text(errors="replace")
        if redact(text) != text:
            summary.write_text(redact(text))
    save_state(sid, state)
    if needed:
        (folder / f"{sid}.json").unlink(missing_ok=True)  # moved to ~/.turnkeeper/state
        write_handoff(root, doc, summary, state, sid)
    if event == "UserPromptSubmit" and state["turns"] == 1:
        remove_old_handoffs(folder, sid)
    if state["turns"] or extra:
        try:
            if state["from"]:
                extra["from"] = state["from"]
            record(sid, root, tool, state, doc, **extra)
        except OSError as exc:
            print(f"TurnKeeper could not save chat totals: {exc}", file=sys.stderr)
    if event == "PreCompact" and tool == "claude" and COMPACT_GUIDE:
        print(COMPACT_TEXT)  # Claude Code adds this to the compaction instructions
    if out or (tool == "codex" and event == "Stop"):  # Codex wants JSON from Stop
        print(json.dumps(out))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # a broken hook must not lock you out
        print(f"turn_limit hook error: {exc}", file=sys.stderr)
        sys.exit(1)
