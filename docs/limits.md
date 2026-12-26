# What works where, and known limits

Version 0.2.0, December 2026.

## Compatibility

| | Tested with | Notes |
|---|---|---|
| Python | 3.9 and 3.14 | No packages needed |
| System | Windows, Mac, Linux | On Windows, the plugin brings the hook. `connect` works only on Mac and Linux |
| Claude Code | 2.1.357 | `/merge`, `/compare`, `/bisect`, delivery with the next message |
| Codex | 0.177.4 | Type `$contextforge:merge`. Trust the hook once in `/hooks` |
| Browser | Current Chrome | Other current browsers should work and have not been tested |
| Claude and ChatGPT exports | Synthetic files in their format | Whether real exports of branched chats repeat the opening messages exactly has not been tested. If they differ, branch inside ContextForge |
| Gemini CLI | Files built from its published export code | Not tried with a real session yet |

## Other tools considered

Only documented, official exports are used. ContextForge does not read browser storage, private APIs or encrypted app data.

| Tool | Status |
|---|---|
| Gemini CLI | Supported since 0.2, through [`/chat share`](https://geminicli.com/docs/reference/commands/) |
| OpenCode | Not yet. It documents [`opencode session export`](https://opencode.ai/docs/cli/), but the JSON shape is not documented and the command was renamed between versions |
| Tools without a documented export | Paste the chat, or ask the assistant for a Markdown handoff and import that |

## Finding decisions

- The offline reader knows English wording only. It misses decisions that are implied.
- A quote proves that a sentence was said. It does not prove that a paraphrase is fair or that the claim is true.
- "Contradictions settled" means the detected ones. The rules compare numbers, months, known either/or choices, and yes against no.
- **Relies on** looks for a word that first came up in an earlier decision and that the other chat has never used. It misses dependencies in different words, and it can name one that does not matter. It never blocks a merge.
- "The AI said this and you never confirmed it" checks whether your next message begins with a word like "yes" or "agreed". If you confirmed it in another way, the mark is wrong. You can still bring the decision over.
- A later decision retires the earlier one it contradicts, using the same rules. A wrong match can hide a decision that still holds; the retired one is shown after "Was".
- How well a signed-in model picks out decisions in `/merge` has not been measured. The automatic tests use a script in place of the model.
- In a session, the assistant is told to wait for your pick. ContextForge checks quotes and contradictions, but it cannot see who chose.

## Bisect

- It assumes that the plan was right, then went wrong once.
- It can only stop on a message in which the reader found a decision.

## Sessions and storage

- The session formats of Claude Code and Codex are internal and can change with any release. Then a session may fail to load, with a message saying so.
- The list covers the 200 newest files of each tool.
- Claude Code deletes sessions after 30 days by default. Imported ones stay in ContextForge.
- A Codex fork whose original file is gone starts at the fork.
- An update reaches Claude, ChatGPT and Gemini chats only when you paste it.
- If the tool is closed at the very moment an update is handed over, the update can arrive twice. It is never lost.
- Codex starts plugin servers in the background, so in the first seconds of a session the tools may be missing.
- The database is not encrypted. The folder is readable only by you on Mac and Linux.
- Exports contain quotes from your chats, and **Whole project** contains all of the text. Read a file before you share it.

## Moving a project

- Chats that Haiku summarised are read again by the offline reader after an import.
- Imported merges count as delivered, because the live session on the first computer already has them.
- Decisions you left out and undone merges are listed in the file, but do not come back as entries in the history.
- Token counts are estimates: characters divided by four.
