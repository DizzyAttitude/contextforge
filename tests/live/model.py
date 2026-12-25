"""A stand-in for the model, so the real programs can be tested without an account. It answers from a script."""
import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def folders():
    """Throwaway folders for everything the programs read or write, so nobody's own settings are touched."""
    d = pathlib.Path(tempfile.mkdtemp(prefix="contextforge-")).resolve()
    out = {n: d / n for n in ("claude", "codex", "work")}
    for f in out.values():
        f.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "CODEX", "OPENAI"))}
    env |= {"CLAUDE_CONFIG_DIR": str(out["claude"]), "CODEX_HOME": str(out["codex"]), "CONTEXTFORGE_DB": str(d / "test.db")}
    os.environ.update({k: env[k] for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "CONTEXTFORGE_DB")})
    return out, env


def run(cmd, env, cwd, timeout=120):
    r = subprocess.run([shutil.which(cmd[0]) or cmd[0], *cmd[1:]], env=env, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    print("$", *cmd[:4], "-> exit", r.returncode)
    if r.returncode:
        print(r.stdout[-1500:], r.stderr[-1500:])
    return r


def serve(reply):
    """`reply(body, n)` gets each request and returns the events to send back. Returns (address, requests)."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        do_HEAD = do_GET

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or "{}")
            if "count_tokens" in self.path or not ("messages" in body or "input" in body):
                return self.do_GET()
            seen.append(body)
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for kind, e in reply(body, len(seen)):
                self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **e})}\n\n".encode())

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}", seen


def check(what, ok):
    print("ok  " if ok else "FAIL", what)
    if not ok:
        sys.exit(1)
