# Compatibility report

Version 0.2.0, 26 December 2026. "Tested" means a check ran on this version. "Earlier" means it last ran on 0.1.0.

## Systems

| | Status | How |
|---|---|---|
| Linux, Python 3.9 and 3.14 | Tested | All automated tests |
| Windows and Mac, Python 3.9 and 3.14 | Earlier | GitHub runs the tests on both after each push |
| Chrome 1440, 1000 and 375 pixels wide | Tested | The whole journey, `tests/live/browser.mjs` |
| Firefox, Safari, Edge | Not tested | |
| Python 3.8 or older | Does not work | |

## Coding tools

| | Status | How |
|---|---|---|
| Claude Code 2.1.357 | Tested | Plugin installed in an empty folder, `/merge` run to the end with a script in place of the model |
| Codex 0.177.4 | Tested | The same |
| A signed-in model that chooses the decisions in `/merge` | Not tested | |
| Other versions | Unknown | Their session files are internal and can change with any release. The tests run weekly to notice it |

## Chats that can be imported

| | Status | How |
|---|---|---|
| Claude and ChatGPT exports | Tested with made-up files | Not tried with a real export. If a branched chat does not repeat its opening word for word, branch inside ContextForge |
| Gemini CLI `/chat share` | Tested with made-up files | The files follow its published export code |
| Pasted text, Markdown handoff | Tested | |
| OpenCode | Not supported | The JSON of its export is not documented |

## Readers

| | Status | How |
|---|---|---|
| Offline rules | Tested and [measured](../evals/README.md) | English only |
| Any command, through the [reader interface](readers.md) | Tested | With small scripts, and measured with Codex on the invented chats |
| `examples/openai_compatible.py` | Tested against a stand-in server | Not tried with a real Ollama, LM Studio or llama.cpp |
| Haiku through Claude Code | Not measured | Claude Code was not signed in where the tests ran |

## Moving between versions

| | Status |
|---|---|
| A 0.1.0 database opened by 0.2.0 | Works. Chats are read again once with the new rules |
| 0.1.0 and 0.2.0 on one database, such as a Codex plugin that is not updated yet | Works. Chats that the older version reads are read again when 0.2.0 starts |
| Project files from 0.2.0 in 0.1.0 | Not supported |
