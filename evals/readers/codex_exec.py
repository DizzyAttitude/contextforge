"""A model reader that uses a signed-in Codex, only for measuring on the invented chats of this corpus.

It uses your Codex plan and sends the text to OpenAI. Codex keeps its file-reading tool even in a read-only sandbox,
and a real chat could contain hostile instructions, so do not point CONTEXTFORGE_READER at this for your own chats.
"""
import json
import pathlib
import subprocess
import sys
import tempfile

ask = json.load(sys.stdin)
with tempfile.TemporaryDirectory() as d:
    schema, out = pathlib.Path(d) / "schema.json", pathlib.Path(d) / "answer.json"
    schema.write_text(json.dumps(ask["schema"]), "utf-8")
    prompt = f"{ask['instructions']}\nUse no tools. The input:\n{json.dumps(ask['input'], ensure_ascii=False)}"
    r = subprocess.run(["codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only", "--disable", "hooks",
                        "--disable", "apps", "-c", "model_reasoning_effort=low", "-C", d, "--output-schema", str(schema), "-o", str(out), "-"], input=prompt, capture_output=True, text=True, encoding="utf-8")
    if r.returncode or not out.exists():
        sys.exit(r.stderr[-400:] or "Codex gave no answer.")
    sys.stdout.buffer.write(out.read_bytes())
