"""A model reader for any server that speaks the OpenAI chat format, such as Ollama, LM Studio or llama.cpp on this computer.

  export CONTEXTFORGE_READER="python3 /path/to/examples/openai_compatible.py"
  export READER_URL=http://127.0.0.1:11434/v1   (the default: Ollama)
  export READER_MODEL=name-of-a-model-you-have
  export READER_KEY=...                         (only for a service that needs one)

With a server on another computer, the text of the chat leaves this one.
"""
import json
import os
import sys
import urllib.request

ask = json.load(sys.stdin)
url = os.environ.get("READER_URL", "http://127.0.0.1:11434/v1").rstrip("/")
model = os.environ.get("READER_MODEL") or sys.exit("Set READER_MODEL to the name of a model on your server.")
body = {
    "model": model, "temperature": 0,
    "messages": [{"role": "system", "content": f"{ask['instructions']}\nAnswer only with JSON in this shape:\n{json.dumps(ask['schema'])}"},
                 {"role": "user", "content": json.dumps(ask["input"], ensure_ascii=False)}],
    "response_format": {"type": "json_schema", "json_schema": {"name": ask["task"], "strict": True, "schema": ask["schema"]}},
}
head = {"Content-Type": "application/json"}
if os.environ.get("READER_KEY"):
    head["Authorization"] = f"Bearer {os.environ['READER_KEY']}"
try:
    with urllib.request.urlopen(urllib.request.Request(f"{url}/chat/completions", json.dumps(body).encode(), head), timeout=230) as r:
        sys.stdout.buffer.write(json.load(r)["choices"][0]["message"]["content"].encode())
except OSError as e:
    sys.exit(f"{url} did not answer: {e}")
