"""Read Claude Code and Codex sessions from disk, and hand approved updates back to them.

Reading never writes. Both vendors call these files internal, so records we do not know are skipped, not guessed.
Handing back uses one documented door that both tools share: a UserPromptSubmit hook that prints extra context.
A session file is never edited.
"""
import functools
import json
import os
import pathlib
import re
import shlex
import shutil
import sys

from .hook import default_db, key

CHUNK = 300_000  # bytes at each end of a file, enough to name a session without reading all of it
ROOT = pathlib.Path(__file__).resolve().parent.parent


def homes():
    return {"Claude Code": pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser(),
            "Codex": pathlib.Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()}


def _parse(lines):
    for line in lines:
        if line.startswith('{"type":"api-request'):  # copies of whole requests, often most of the file
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            yield d


def _file(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        yield from _parse(f)


def _ends(path):
    """The records in the first and last part of a file."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(CHUNK)
        f.seek(max(CHUNK, size - CHUNK))
        tail = f.read()
    return [list(_parse(b.decode("utf-8", "replace").splitlines())) for b in (head, tail)]


def _dict(x):
    return x if isinstance(x, dict) else {}


def _blocks(content):
    """The text of a message, whichever way a tool stores it."""
    if isinstance(content, str):
        return content
    kinds = ("text", "input_text", "output_text")
    return "\n\n".join(b["text"] for b in content or [] if isinstance(b, dict) and str(b.get("type")).lower() in kinds and isinstance(b.get("text"), str))


# ---------- Claude Code ----------

NOISE = re.compile(r"\s*(<(command-name|command-message|local-command|bash-|task-notification)|\[Request interrupted)")


def _claude_text(d):
    """What the person typed, or the reply that ended a turn. Tool calls, thinking and progress notes stay out."""
    m = _dict(d.get("message"))
    text = _blocks(m.get("content"))
    if d["type"] == "assistant":
        return text.strip() if m.get("stop_reason") in ("end_turn", "stop_sequence") and not d.get("isApiErrorMessage") else ""
    if d.get("isMeta") or d.get("isCompactSummary") or _dict(d.get("origin")).get("kind", "human") != "human":
        return ""
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S)
    args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
    return (args.group(1) if args else "" if NOISE.match(text) else text).strip()


def _claude_messages(path):
    """Follow parents back from the last message, so rewound and side paths stay out."""
    nodes, last = {}, None
    for d in _file(path):
        u = d.get("uuid")
        if not isinstance(u, str) or d.get("isSidechain"):
            continue
        said = d.get("type") in ("user", "assistant")
        parent = d.get("parentUuid")
        if d.get("subtype") == "compact_boundary":  # its link back can name a message the file does not have
            parent = d["logicalParentUuid"] if d.get("logicalParentUuid") in nodes else last
        nodes[u] = (parent, d.get("type"), _claude_text(d) if said else "")
        last = u if said else last
    out, seen = [], set()
    while last in nodes and last not in seen:
        seen.add(last)
        parent, role, text = nodes[last]
        if text:
            out.append({"id": key(last), "role": role, "text": text})
        last = parent
    return out[::-1]


@functools.lru_cache(2000)
def _claude_card(path, stamp):
    head, tail = _ends(path)
    title, first, root, cwd, origins = "", "", None, "", set()
    for d in head + tail:
        title = str(d.get("customTitle") or d.get("aiTitle") or title)
        cwd = cwd or str(d.get("cwd") or "")
        if d.get("type") == "derived-from" and isinstance(d.get("sessions"), list):
            origins |= {key(_dict(x).get("id")) for x in d["sessions"]}
        root = root or (d.get("uuid") if not d.get("isSidechain") else None)  # a fork keeps the ids it copied
        if not first and d.get("type") == "user" and not d.get("isSidechain"):
            first = _claude_text(d)
    return first and {"title": title or first, "cwd": cwd, "family": key(root), "origins": origins}


# ---------- Codex ----------

def _codex_files():
    """One conversation can span several files. Each file is named after its own id."""
    home, out = homes()["Codex"], {}
    for folder in ("sessions", "archived_sessions"):
        for f in (home / folder).glob("**/rollout-*.jsonl"):
            out[f.stem[-36:]] = f
    return out


def _codex_messages(files, file_id, end=None, seen=()):
    """(messages, complete). A forked or continued file starts from a position in another file."""
    if file_id not in files or file_id in seen:
        return [], False
    before, whole, items, raw = [], True, [], []
    for n, d in enumerate(_file(files[file_id])):
        if end is not None and isinstance(d.get("ordinal"), int) and d["ordinal"] >= end:
            break
        p = _dict(d.get("payload"))
        if n == 0:
            base = _dict(p.get("history_base"))
            if base:
                before, whole = _codex_messages(files, base.get("thread_id"), base.get("end_ordinal_exclusive"), (*seen, file_id))
        item = _dict(p.get("item"))
        if item.get("type") in ("UserMessage", "AgentMessage") and item.get("phase") in (None, "final_answer"):
            items.append(("user" if item["type"] == "UserMessage" else "assistant", item.get("id"), _blocks(item.get("content"))))
        elif p.get("type") == "message" and p.get("role") in ("user", "assistant") and p.get("phase") in (None, "final_answer"):
            text = _blocks(p.get("content"))
            if p["role"] == "assistant" or not re.match(r"\s*(<[a-z_]+|# AGENTS\.md)", text):
                raw.append((p["role"], p.get("id"), text))
    out = []
    for role, id_, text in items or raw:  # older versions wrote only raw messages
        if text.startswith("# Files mentioned by the user"):
            text = text.partition("## My request for Codex:")[2] or text
        if text.strip():
            out.append({"id": key(id_ or [file_id, len(out)]), "role": role, "text": text.strip()})
    return before + out, whole


@functools.lru_cache(2000)
def _codex_card(path, stamp):
    head, _ = _ends(path)
    meta = _dict(head[0].get("payload")) if head and head[0].get("type") == "session_meta" else {}
    if not meta.get("id") or meta.get("thread_source") == "subagent" or isinstance(meta.get("source"), dict):
        return None
    first = next((_blocks(i.get("content")) for i in (_dict(_dict(d.get("payload")).get("item")) for d in head) if i.get("type") == "UserMessage"), "")
    first = first.partition("## My request for Codex:")[2].strip() or first
    return {"title": first, "cwd": str(meta.get("cwd") or ""), "family": key(meta.get("forked_from_id") or meta["id"]), "origins": {key(meta.get("forked_from_id"))}, "thread": meta["id"]}


# ---------- both ----------

def find(limit=200):
    """Recent sessions, newest first. shortcut: only the newest `limit` files per tool are looked at."""
    home, out = homes(), []
    newest = lambda fs: sorted(((f.stat().st_mtime, f) for f in fs), reverse=True)[:limit]
    for when, f in newest((home["Claude Code"] / "projects").glob("*/*.jsonl")):
        card = _claude_card(f, when)
        if card:
            out.append(dict(card, id=key(f.stem), tool="Claude Code", file=f, updated=when))
    names, seen = {}, set()
    if (index := home["Codex"] / "session_index.jsonl").exists():
        names = {d.get("id"): d.get("thread_name") for d in _file(index)}
    for when, f in newest(_codex_files().values()):
        card = _codex_card(f, when)
        if card and card["thread"] not in seen:  # the newest file of a conversation continues the others
            seen.add(card["thread"])
            title = names.get(card["thread"]) or card["title"]
            if title:
                out.append(dict(card, title=title, id=key(card["thread"]), tool="Codex", file=f, updated=when))
    for s in out:
        title = re.sub(r"\s+", " ", s["title"]).strip()
        s["title"] = title if len(title) <= 70 else (title[:70].rpartition(" ")[0] or title[:70]) + "…"
        s["project"] = pathlib.PurePath(s["cwd"]).name or "No folder"
    return sorted(out, key=lambda s: -s["updated"])


def load(session):
    """A session from find(), with its messages."""
    if session["tool"] == "Codex":
        messages, whole = _codex_messages(_codex_files(), session["file"].stem[-36:])
    else:
        messages, whole = _claude_messages(session["file"]), True
    if not messages:
        raise ValueError(f"No messages could be read from “{session['title']}”. {session['tool']} may have changed its file format.")
    return {"id": session["id"], "source": session["tool"], "title": session["title"], "messages": messages, "whole": whole, "project": session.get("project"), "updated": session.get("updated")}


# ---------- the hook ----------

def settings_files():
    h = homes()
    return {"Claude Code": h["Claude Code"] / "settings.json", "Codex": h["Codex"] / "hooks.json"}


def _ours(group):
    return any(re.search(r"contextforge hook|run\.py'? hook", str(_dict(x).get("command"))) for x in _dict(group).get("hooks") or [])


def _read_settings(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8") or "{}")
    except ValueError:
        data = None
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not isinstance(hooks.get("UserPromptSubmit", []), list):
        raise ValueError(f"{path} is not in the expected shape, so it was left alone.")
    return data


def _tidy(path):
    home = pathlib.Path.home()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _plugin_on(tool):
    """The plugin brings the same hook with it."""
    try:
        if tool == "Claude Code":
            on = _dict(_read_settings(settings_files()[tool]).get("enabledPlugins"))
            return any(k.startswith("contextforge@") and v is not False for k, v in on.items())
        text = (homes()[tool] / "config.toml").read_text("utf-8")
        part = re.search(r'\[plugins\."contextforge@[^\n]*\]([^\[]*)', text)
        return bool(part) and not re.search(r"enabled\s*=\s*false", part[1])
    except (ValueError, OSError):
        return False


def connected(db_path):
    """Which tools ask this database for updates. The tools' own settings are the only record of it."""
    out, want, usual = {}, command(db_path), pathlib.Path(db_path).resolve() == pathlib.Path(default_db()).resolve()
    for tool, path in settings_files().items():
        plugin = usual and _plugin_on(tool)
        try:
            hook = any(_dict(x).get("command") == want for g in _read_settings(path).get("hooks", {}).get("UserPromptSubmit", []) for x in _dict(g).get("hooks") or [])
        except (ValueError, OSError):
            hook = False
        out[tool] = {"file": _tidy(path), "on": hook or plugin, "plugin": plugin}
    return out


def command(db_path):
    # -I keeps Python from importing modules out of whatever project the session runs in.
    return f"{shlex.quote(sys.executable)} -I {shlex.quote(str(ROOT / 'run.py'))} hook --db {shlex.quote(str(pathlib.Path(db_path).resolve()))}"


def connect(tool, db_path, on=True):
    """Add or remove our one hook in a tool's settings. Everything else in the file stays as it is."""
    path = settings_files()[tool]
    if on and os.name == "nt":
        raise ValueError("On Windows, install the ContextForge plugin instead. It brings this connection with it.")
    if on and not path.parent.is_dir():
        raise ValueError(f"{tool} is not set up on this computer: {path.parent} does not exist.")
    data = _read_settings(path)
    groups = [g for g in data.get("hooks", {}).get("UserPromptSubmit", []) if not _ours(g)]
    if on:
        groups.append({"hooks": [{"type": "command", "command": command(db_path), "timeout": 10}]})
    hooks = {k: v for k, v in data.get("hooks", {}).items() if k != "UserPromptSubmit"} | ({"UserPromptSubmit": groups} if groups else {})
    new = {k: v for k, v in data.items() if k != "hooks"} | ({"hooks": hooks} if hooks else {})
    if new == data:
        return path
    if on and path.exists():
        shutil.copy2(path, path.with_name(path.name + ".before-contextforge"))
    real = path.resolve()  # keep a symlinked settings file a symlink
    temp = real.with_name(real.name + ".tmp")
    temp.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n", "utf-8")
    if real.exists():
        shutil.copymode(real, temp)
    os.replace(temp, real)
    return path
