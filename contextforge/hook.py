"""Runs each time a prompt is sent in Claude Code or Codex, so it imports as little as possible.

It must never stand in the way: any problem means no output.
"""
import json
import os
import sys


def default_db():
    """One file for the commands in Claude Code and Codex and for the web page."""
    return os.environ.get("CONTEXTFORGE_DB") or os.path.join(os.path.expanduser("~"), ".contextforge", "contextforge.db")


def key(external):
    """Ids come from files we do not control, so only a hash of them is stored or shown."""
    import hashlib
    return "s" + hashlib.sha256(str(external).encode()).hexdigest()[:15]


def deliver(db, session_id, now):
    """The approved updates a live session has not received yet, marked as received."""
    query = """SELECT m.id, m.text FROM updates u JOIN messages m ON m.id=u.message_id JOIN conversations c ON c.id=u.into_conversation
               WHERE c.session=? AND u.delivered IS NULL ORDER BY m.rowid"""
    if not db.execute(query, (session_id,)).fetchone():
        return ""
    db.execute("BEGIN IMMEDIATE")  # two hooks may run at once, and only one of them may hand the update over
    rows = db.execute(query, (session_id,)).fetchall()
    db.executemany("UPDATE updates SET delivered=? WHERE message_id=?", [(now, r[0]) for r in rows])
    return "\n".join(r[1] for r in rows)


def main(db_path=None):
    try:
        db_path = db_path or default_db()
        if not os.path.exists(db_path):
            return
        import sqlite3
        import time
        db = sqlite3.connect(db_path, timeout=2)
        text = deliver(db, key(json.load(sys.stdin)["session_id"]), time.time())
        if text:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}}), flush=True)
            db.commit()  # only once it is handed over
    except Exception:
        pass
