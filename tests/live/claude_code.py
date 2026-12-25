"""The whole /merge in real Claude Code: python3 tests/live/claude_code.py"""
import json
import re
import uuid

from model import ROOT, check, folders, run, serve

from contextforge import core, mcp, sessions

TOOL = "mcp__plugin_contextforge_contextforge__"
at, env = folders()
main, fork = str(uuid.uuid4()), str(uuid.uuid4())
said = [("user", "We decided the launch budget is 50,000 rupees."), ("assistant", "Noted."),
        ("user", "Let’s go with a launch budget of 30,000 rupees instead."), ("assistant", "Agreed."), ("user", "And use SQLite for the storage."), ("assistant", "Fine.")]
ids = [str(uuid.uuid4()) for _ in said]
folder = at["claude"] / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(at["work"]))
folder.mkdir(parents=True)
for sid, rows in ((main, said[:2]), (fork, said)):
    lines = []
    for i, (who, text) in enumerate(rows):
        m = {"role": who, "content": text if who == "user" else [{"type": "text", "text": text}]}
        if who == "assistant":
            m |= {"id": f"msg_{i}", "type": "message", "model": "x", "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}
        lines.append(json.dumps({"parentUuid": ids[i - 1] if i else None, "isSidechain": False, "userType": "external", "cwd": str(at["work"]), "sessionId": sid, "version": "2.1.0", "type": who, "message": m, "uuid": ids[i], "timestamp": f"2026-01-01T00:00:0{i}.000Z"}))
    (folder / f"{sid}.jsonl").write_text("\n".join(lines) + "\n", "utf-8")


def script(body):
    """What a model does when it follows skills/merge/SKILL.md."""
    text = json.dumps(body["messages"], ensure_ascii=False)
    if "Merge decisions between" not in text:
        return {"type": "text", "text": "ok"}
    if TOOL + "merge" not in [t["name"] for t in body["tools"]] and "toolu_search" not in text:
        return {"type": "tool_use", "id": "toolu_search", "name": "ToolSearch", "input": {"query": f"select:{TOOL}chats,{TOOL}read_chat,{TOOL}merge"}}
    session = re.search(r"session id: ([0-9a-f-]{36})", text)[1]
    n = len(set(re.findall(r'"tool_use_id": "(toolu_\d)"', text)))
    other = re.search(r"- [^\[]*\[(s[0-9a-f]{15})\], Claude Code", text)
    if n == 3 or (n and not other):
        return {"type": "text", "text": "Finished."}
    name, args = [("chats", {}), ("read_chat", {"chat": other and other[1], "from_message": 3}),
                  ("merge", {"chat": other and other[1], "into": "here", "decisions": [{"text": "The launch budget is 30,000 rupees.", "quote": "Let’s go with a launch budget of 30,000 rupees", "message": 3, "replaces": {"quote": "the launch budget is 50,000 rupees", "message": 1}}]})][n]
    return {"type": "tool_use", "id": f"toolu_{n}", "name": TOOL + name, "input": {"session": session, **args}}


def reply(body, n):
    b = script(body)
    tool = b["type"] == "tool_use"
    msg = {"id": f"msg_r{n}", "type": "message", "role": "assistant", "model": body["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
    yield "message_start", {"message": msg}
    yield "content_block_start", {"index": 0, "content_block": b | ({"input": {}} if tool else {"text": ""})}
    yield "content_block_delta", {"index": 0, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])} if tool else {"type": "text_delta", "text": b["text"]}}
    yield "content_block_stop", {"index": 0}
    yield "message_delta", {"delta": {"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 1}}
    yield "message_stop", {}


address, seen = serve(reply)
env |= {"ANTHROPIC_BASE_URL": address, "ANTHROPIC_API_KEY": "none", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
check("the plugin is valid", run(["claude", "plugin", "validate", str(ROOT)], env, at["work"]).returncode == 0)
check("the marketplace is added", run(["claude", "plugin", "marketplace", "add", str(ROOT)], env, at["work"]).returncode == 0)
check("the plugin is installed", run(["claude", "plugin", "install", "contextforge@contextforge"], env, at["work"]).returncode == 0)
r = run(["claude", "-p", "/merge", "--resume", main, "--allowedTools", TOOL + "merge"], env, at["work"])
last = json.dumps(seen[-1]["messages"], ensure_ascii=False)
if "The person approved this update" not in last:
    print(last[-3000:])
check("/merge finds the branch, reads it and records the picked decision", "Merged. The person approved this update" in last)
db = core.connect(env["CONTEXTFORGE_DB"])
check("it counts as delivered", tuple(db.execute("SELECT count(*), sum(delivered IS NOT NULL) FROM updates").fetchone()) == (1, 1))
a = {"session": fork, "chat": sessions.key(main), "into": "there", "decisions": [{"text": "The storage is SQLite.", "quote": "use SQLite for the storage", "message": 5}]}
mcp.answer(db, {"method": "tools/call", "params": {"name": "merge", "arguments": a}})
n = len(seen)
run(["claude", "-p", "--resume", main, "hello again"], env, at["work"])
check("a decision sent from the other chat arrives with the next message", "The storage is SQLite." in json.dumps([b["messages"] for b in seen[n:]]))
