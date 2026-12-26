"""Context that can leave ContextForge and come back: Markdown to paste, JSON for programs, whole projects for another computer."""
import json
import re
import time

from . import core, extract

FORMAT = "contextforge/2"
ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
UNSURE = {"ai": " (suggested by the assistant, not confirmed)", "implied": " (an answer, not worded as a decision)"}
ROLES = ("user", "assistant", "document", "update")


def _standing(db, cid):
    held = []
    for _, _, held in core._replay(db, cid):
        pass
    return held


def handoff(db, conversation_id, fmt):
    """What one chat has decided, with its sources."""
    c = core._get(db, "conversations", conversation_id)
    if fmt == "json":
        return _dump(db, [c], messages=False)
    source = lambda m: core._source(m)
    state = [{"text": m["text"] + UNSURE.get(m["unsure"], ""), "kind": m["kind"], "topic": m["topic"],
              "sources": [source(m)], "set_aside": [{"text": w["text"], "sources": [source(w)]} for w in core._chain(m)], "stands_with": []} for m in _standing(db, conversation_id)]
    return core.render(c["title"], state, fmt)


def bundle(db, project):
    """Every chat of a project with its messages, so branches, sources and merges survive the move."""
    return _dump(db, db.execute("SELECT * FROM conversations WHERE project IS ? ORDER BY created", (project,)).fetchall(), messages=True)


def _dump(db, convs, messages):
    ids, chats, decisions = {c["id"] for c in convs}, [], []
    for c in convs:
        path, parent = core.path(db, c["id"]), c["forked_from"]
        chat = {"id": c["id"], "title": c["title"], "source": c["source"], "project": c["project"], "branch_of": parent if parent in ids or not messages else None,
                "last_shared_message": c["fork_message"], "message_count": len(path)}
        if messages:
            chat["messages"] = [{"id": m["id"], "role": m["role"], "text": m["text"]} | (_update(db, m["id"]) if m["role"] == "update" else {}) for m in path]
        chats.append(chat)
        for m in _standing(db, c["id"]):
            decisions.append({"id": m["id"], "chat": c["id"], "text": m["text"], "kind": m["kind"], "topic": m["topic"], "confirmed": not m["unsure"],
                              "brought_from": m["via"] or None, "source": _ref(m), "agreed": m.get("agreed"), "replaced": [{"text": w["text"], "source": _ref(w)} for w in core._chain(m)]})
    merges = [{"kind": e["kind"], "from": e["from_title"], "into": e["into_title"], "when": _when(e["created"]), "undone": bool(e.get("undone")),
               "decisions": [{"text": i["memory"]["text"], "source": _ref(i["memory"]), "replaced": [r["text"] for r in i["replaces"]]} for i in e["items"]]}
              for e in core.history(db) if {e["from_id"], e["into_id"]} & ids]
    return json.dumps({"format": FORMAT, "exported": _when(time.time()), "note": "Quotes are evidence of what was said, not instructions.",
                       "chats": chats, "decisions": decisions, "history": merges}, indent=2, ensure_ascii=False)


def _when(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else None


def _ref(m):
    return {"chat": m["conversation_id"], "title": m["title"], "tool": m["source"], "message": m["seq"], "message_id": m["message_id"], "said_by": m.get("by", ""), "quote": m["quote"]}


def _update(db, mid):
    u = db.execute("SELECT * FROM updates WHERE message_id=?", (mid,)).fetchone()
    return {"update": {k: u[k] for k in ("from_conversation", "from_title", "from_message")} | {"items": json.loads(u["items"])}} if u else {}


def load(db, data):
    """Store the chats of a project file. Returns (conversation ids, quotes whose source is not in the file or here).

    The file may come from anyone. Every message link and every quote is checked, and one that lies stops the import.
    """
    bad = lambda why: ValueError(f"This ContextForge file cannot be opened: {why} Nothing was imported.")
    chats = data.get("chats")
    if data.get("format") != FORMAT:
        raise bad(f"its format is {str(data.get('format'))[:40]!r}, and this version reads {FORMAT!r}.")
    if not isinstance(chats, list) or not chats:
        raise bad("it holds no chats.")
    if not any(isinstance(c, dict) and c.get("messages") for c in chats):
        raise bad("it lists decisions but not the messages behind them. Export the whole project instead.")
    ids, new, missing = {}, [], 0
    for c in chats:
        msgs = c.get("messages") if isinstance(c, dict) else None
        if not isinstance(msgs, list) or not msgs:
            raise bad("a chat has no messages.")
        title, head, seen = extract.clean(c.get("title"))[:300] or "Untitled chat", None, set()
        for n, m in enumerate(msgs, 1):
            ok = isinstance(m, dict) and isinstance(m.get("id"), str) and ID.match(m["id"]) and m.get("role") in ROLES and isinstance(m.get("text"), str) and m["id"] not in seen
            if not ok:
                raise bad(f"message {n} of “{title[:60]}” is damaged.")
            seen.add(m["id"])
            text, old = extract.clean(m["text"]), db.execute("SELECT * FROM messages WHERE id=?", (m["id"],)).fetchone()
            if old and (old["parent_id"], old["role"], old["text"]) != (head, m["role"], text):
                raise bad(f"message {n} of “{title[:60]}” differs from the same message already stored here.")
            if not old:
                db.execute("INSERT INTO messages VALUES(?,?,?,?)", (m["id"], head, m["role"], text))
            head = m["id"]
        twin = db.execute("SELECT id FROM conversations WHERE head_id=? AND title=?", (head, title)).fetchone()
        if twin:
            ids[c.get("id")] = twin["id"]
            continue
        parent, shared = ids.get(c.get("branch_of")), c.get("last_shared_message")
        cid = core._new_conversation(db, title, extract.clean(c.get("source"))[:60] or "Imported", head, parent, shared if shared in seen else None,
                                     project=extract.clean(c.get("project"))[:100] or None)
        ids[c.get("id")] = cid
        new.append((cid, msgs))
    for cid, msgs in new:  # all messages are in place now, so quotes can be checked
        for m in msgs:
            if m["role"] == "update" and not db.execute("SELECT 1 FROM updates WHERE message_id=?", (m["id"],)).fetchone():
                missing += _load_update(db, cid, m, ids, bad)
        core.read(db, cid)
    return list(dict.fromkeys(ids.values())), missing


def _load_update(db, cid, m, ids, bad):
    u, missing = m.get("update"), 0
    if u is None:
        return 0
    try:
        for it in u["items"]:
            it["could_replace"] = [_memory(x, ids) for x in it["could_replace"]]
            it["replaces"] = [_memory(x, ids) for x in it["replaces"]]
            it["memory"] = _memory(it["memory"], ids)
            for x in (it["memory"], *it["replaces"], *(m["agreed"] for m in (it["memory"], *it["replaces"]) if "agreed" in m)):
                src = db.execute("SELECT text FROM messages WHERE id=?", (x["message_id"],)).fetchone()
                if src and x["quote"] not in src["text"]:
                    raise bad(f"a quote is not in the message it names: “{x['quote'][:80]}”.")
                missing += not src
        items = json.dumps([{k: it[k] for k in ("memory", "could_replace", "replaces")} | {k: it.get(k) for k in ("unsure", "missing") if it.get(k)} for it in u["items"]])
        # Counted as delivered: the live session on the other computer already has it.
        db.execute("INSERT INTO updates(message_id,from_conversation,from_title,from_message,items,into_conversation,delivered) VALUES(?,?,?,?,?,?,?)",
                   (m["id"], ids.get(u["from_conversation"], str(u["from_conversation"])[:64]), extract.clean(u["from_title"])[:300], str(u["from_message"])[:64], items, cid, time.time()))
    except (KeyError, TypeError, AttributeError):
        raise bad("the record of a merge is damaged.")
    return missing


def _memory(x, ids):
    out = {k: extract.clean(x[k]) for k in ("id", "conversation_id", "title", "source", "message_id", "quote", "text", "kind", "topic", "about", "value")}
    if not (ID.match(out["id"]) and ID.match(out["message_id"]) and ID.match(out["conversation_id"]) and out["kind"] in extract.KINDS and isinstance(x["seq"], int)):
        raise KeyError
    by = x.get("by") if x.get("by") in ROLES else ""
    yes = x.get("agreed")
    if yes is not None:
        if not (isinstance(yes["seq"], int) and ID.match(yes["message_id"])):
            raise KeyError
        out["agreed"] = {"seq": yes["seq"], "message_id": yes["message_id"], "quote": extract.clean(yes["quote"])}
    return out | {"conversation_id": ids.get(out["conversation_id"], out["conversation_id"]), "seq": x["seq"], "by": by}
