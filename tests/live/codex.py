"""Merging a Claude Code chat into real Codex: python3 tests/live/codex.py"""
import json

from model import ROOT, check, folders, run, serve

from contextforge import core, mcp, sessions

at, env = folders()
said = [("a1", None, "We are choosing the storage for the notes app."), ("a2", "a1", "Let’s use SQLite for the storage."), ("a3", "a2", "And launch in June.")]
folder = at["claude"] / "projects/notes"
folder.mkdir(parents=True)
(folder / "strategy.jsonl").write_text("".join(json.dumps({"type": "user", "uuid": u, "parentUuid": p, "cwd": str(at["work"]), "isSidechain": False, "message": {"role": "user", "content": t}}) + "\n" for u, p, t in said), "utf-8")
other = sessions.key("strategy")
STEPS = [("chats", {"search": "storage"}), ("read_chat", {"chat": other}),
         ("merge", {"chat": other, "into": "here", "decisions": [{"text": "The storage is SQLite.", "quote": "Let’s use SQLite for the storage", "message": 2}]})]


def reply(body, n):
    ours = next((t for t in body.get("tools", []) if "contextforge" in str(t.get("name"))), None)
    done = sum(i.get("type") == "function_call_output" and str(i.get("call_id")).startswith("step") for i in body["input"])
    item = {"type": "message", "id": f"m{n}", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": "Finished.", "annotations": []}]}
    if "hello again" not in json.dumps(body["input"]) and done < len(STEPS):
        name, args = STEPS[done]
        if ours:
            item = {"type": "function_call", "id": f"f{n}", "call_id": f"step{done}", "name": name, "namespace": ours["name"], "arguments": json.dumps(args)}
        elif n < 20:  # Codex starts plugin servers in the background, so give it a moment
            item = {"type": "function_call", "id": f"f{n}", "call_id": f"wait{n}", "name": "exec_command", "arguments": json.dumps({"cmd": "sleep 1"})}
    yield "response.created", {"response": {"id": f"r{n}"}}
    yield "response.output_item.done", {"output_index": 0, "item": item}
    yield "response.completed", {"response": {"id": f"r{n}", "output": [item], "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}}


address, seen = serve(reply)
env["MODEL_KEY"] = "none"
check("the marketplace is added", run(["codex", "plugin", "marketplace", "add", str(ROOT)], env, at["work"]).returncode == 0)
check("the plugin is installed", run(["codex", "plugin", "add", "contextforge@contextforge"], env, at["work"]).returncode == 0)
cfg = at["codex"] / "config.toml"
cfg.write_text(f'model="x"\nmodel_provider="local"\n{cfg.read_text("utf-8")}\n[model_providers.local]\nname="local"\nbase_url="{address}/v1"\nwire_api="responses"\nenv_key="MODEL_KEY"\n', "utf-8")
go = ["codex", "exec", "--skip-git-repo-check", "--dangerously-bypass-hook-trust"]  # the hook under test is our own
run([*go, "We decided the launch budget is 50,000 rupees."], env, at["work"], 240)
last = json.dumps(seen[-1]["input"], ensure_ascii=False) if seen else "Codex never asked the model."
if "The person approved this update" not in last:
    print(last[-3000:])
check("the plugin's tools find the chat, read it and record the picked decision", "The person approved this update" in last)
db = core.connect(env["CONTEXTFORGE_DB"])
here = next(s["id"] for s in sessions.find() if s["tool"] == "Codex")
a = {"session": "strategy", "chat": here, "into": "there", "decisions": [{"text": "The launch is in June.", "quote": "launch in June", "message": 3}]}
mcp.answer(db, {"method": "tools/call", "params": {"name": "merge", "arguments": a}})
n, thread = len(seen), next(at["codex"].glob("sessions/**/*.jsonl")).stem[-36:]
run(["codex", "exec", "resume", *go[2:], thread, "hello again"], env, at["work"], 240)
check("a decision sent from the other chat arrives with the next message", "The launch is in June." in json.dumps(seen[n:]))
