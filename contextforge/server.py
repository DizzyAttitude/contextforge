"""Local web server and commands. Run: python3 -m contextforge"""
import argparse
import json
import mimetypes
import pathlib
import sys
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import core, sessions
from .hook import default_db

ROOT = pathlib.Path(__file__).parent
DEMO = ROOT.parent / "demo"
MAX_BODY = 60_000_000


DEMOS = {"branches": "Revision app plan", "chats": "Field app plan"}


def load_demo(db, name):
    for f in sorted((DEMO / name).glob("*.json")) if name in DEMOS else ():
        core.import_text(db, f.name, f.read_text("utf-8"))
    core.create_context(db, DEMOS[name])


def list_sessions(db):
    have = {r["session"] for r in db.execute("SELECT session FROM conversations")}
    found = sessions.find()
    return {"sessions": [{k: s[k] for k in ("id", "tool", "title", "project", "updated")} | {"imported": s["id"] in have, "family": s["family"]} for s in found]}


SEEN = {}  # conversation id -> when its session file last changed, so an unchanged file is not read twice


def sync(db, ids):
    """Read the named sessions from disk again, or for the first time."""
    out, found = {"ids": [], "new": 0, "gaps": 0}, sessions.find()
    have, read = {r["session"]: r["id"] for r in db.execute("SELECT id, session FROM conversations")}, {}
    families = {s["family"] for s in found if s["id"] in ids}
    wanted = [s for s in found if s["id"] in ids or s["id"] in have and s["family"] in families]
    family = {s["id"] for s in wanted}
    # Known chats go first, so a new branch keeps the updates they were given. Then originals, then their forks.
    for s in sorted(wanted, key=lambda s: (s["id"] not in have, bool(s["origins"] & family), s["updated"])):
        if s["id"] in have and SEEN.get(have[s["id"]]) == s["updated"]:
            if s["id"] in ids:
                out["ids"].append(have[s["id"]])
            continue
        try:
            loaded = sessions.load(s)
        except ValueError:
            if s["id"] in have:
                continue  # keep what was read before
            raise
        cid, new = core.sync_session(db, loaded)
        if s["id"] in ids:
            out["ids"].append(cid)
        out["new"] += new
        out["gaps"] += not loaded["whole"]
        read[cid] = s["updated"]
    SEEN.update(read)
    return out


def refresh(db):
    """Pick up what was written in every imported session since it was last read."""
    ids = [r["session"] for r in db.execute("SELECT session FROM conversations WHERE session IS NOT NULL")]
    return {"new": sync(db, ids)["new"] if ids else 0}


def connect(tool, on):
    if tool not in sessions.settings_files():
        raise ValueError("Unknown tool.")
    sessions.connect(tool, Handler.db_path, on)


POST = {
    "import-sessions": lambda db, b: sync(db, b["ids"]),
    "refresh": lambda db, b: refresh(db),
    "connect": lambda db, b: connect(b["tool"], bool(b["on"])),
    "import": lambda db, b: {"ids": core.import_text(db, b["name"], b["text"])},
    "demo": lambda db, b: load_demo(db, b["name"]),
    "branch": lambda db, b: {"id": core.branch(db, b["conversation"], b["message"], b["title"])},
    "message": lambda db, b: core.add_message(db, b["conversation"], b["role"], b["text"]),
    "delete": lambda db, b: core.delete_conversation(db, b["conversation"]),
    "read": lambda db, b: {"dropped": core.read(db, b["conversation"], b["reader"])},
    "crosscheck": lambda db, b: {"found": core.cross_check(db, b["a"], b["b"])},
    "context": lambda db, b: {"id": core.create_context(db, b["title"])},
    "preview": lambda db, b: core.preview(db, b["context"], b["conversations"], b["picks"], b["choices"]),
    "merge": lambda db, b: {"id": core.merge(db, b["context"], b["conversations"], b["picks"], b["choices"], b["hash"])},
    "branches": lambda db, b: core.branches(db, b["a"], b["b"], b["picks"], b["keep"]),
    "bring": lambda db, b: {"done": core.bring(db, b["a"], b["b"], b["picks"], b["keep"], b["hash"])},
    "bisect": lambda db, b: core.bisect(db, b["conversation"], b.get("good", 0), b.get("bad")),
    "undo-updates": lambda db, b: core.undo_updates(db, b["done"]),
    "checkpoint": lambda db, b: {"id": core.checkpoint(db, b["context"], b["label"])},
    "rollback": lambda db, b: {"id": core.rollback(db, b["commit"])},
}


class Handler(BaseHTTPRequestHandler):
    db_path = ""

    def _local(self):
        # Other websites must not reach this server through the browser.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        origin = self.headers.get("Origin")
        return host in ("127.0.0.1", "localhost") and (not origin or urllib.parse.urlparse(origin).netloc == self.headers.get("Host"))

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _run(self, fn):
        if not self._local():
            return self._send(403, {"error": "Only this computer can use ContextForge."})
        db = core.connect(self.db_path)
        try:
            with db:  # one transaction per request: it all lands or none of it does
                result = fn(db)
            self._send(200, result if result is not None else {"ok": True})
        except core.Conflict as e:
            self._send(409, {"error": str(e)})
        except KeyError as e:
            self._send(404, {"error": f"Not found: {e.args[0] if e.args else ''}"})
        except (ValueError, TypeError, AttributeError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": f"Something broke and nothing was saved: {e}"})
        finally:
            db.close()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        if url.path == "/api/state":
            return self._run(lambda db: core.overview(db) | {"connected": sessions.connected(self.db_path)})
        if url.path == "/api/sessions":
            return self._run(list_sessions)
        if url.path == "/api/conversation":
            return self._run(lambda db: {"messages": core.path(db, q["id"])})
        if url.path == "/api/export":
            return self._run(lambda db: {"text": core.export(db, q["commit"], q["format"])})
        f = (ROOT / "static" / (url.path.lstrip("/") or "index.html")).resolve()
        if f.is_file() and f.is_relative_to((ROOT / "static").resolve()):
            return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
        self._send(404, {"error": "Not found."})

    def do_POST(self):
        fn = POST.get(self.path.removeprefix("/api/"))
        size = int(self.headers.get("Content-Length") or 0)
        if not fn or size > MAX_BODY:
            self.close_connection = True
            return self._send(404 if not fn else 413, {"error": "Not found." if not fn else "That file is over 60 MB."})
        raw = self.rfile.read(size)
        self._run(lambda db: fn(db, json.loads(raw or b"{}")))

    def log_message(self, *a):
        pass


def main():
    p = argparse.ArgumentParser(prog="contextforge")
    p.add_argument("do", nargs="?", default="serve", choices=["serve", "connect", "disconnect", "mcp"],
                   help="connect: let approved updates reach Claude Code and Codex by themselves. disconnect: undo that")
    p.add_argument("--port", type=int, default=4173)
    p.add_argument("--db", default=default_db())
    a = p.parse_args()
    if a.do == "mcp":
        from . import mcp
        return mcp.serve(a.db)
    if a.do != "serve":
        for tool in sessions.settings_files():
            try:
                path = sessions.connect(tool, a.db, a.do == "connect")
                print(f"{tool}: {'connected' if a.do == 'connect' else 'disconnected'} ({path})")
            except (ValueError, OSError) as e:
                print(f"{tool}: skipped. {e}")
        if a.do == "connect":
            print("In Codex, open /hooks once and trust the new hook. Codex skips it until you do.")
        return
    Handler.db_path = a.db
    core.connect(a.db).close()
    print(f"ContextForge is running at http://127.0.0.1:{a.port}", flush=True)
    try:
        ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
