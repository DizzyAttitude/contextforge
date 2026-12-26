# Known limits

Version 0.2.0, December 2026. What works on which computer and with which tools is in the [compatibility report](compatibility.md).

## Finding decisions

- The offline reader knows English wording only. On invented test chats it shows 83% of the decisions and labels 52% as decided ([measured](../evals/README.md)). Long real chats have not been measured and will be harder.
- An answer that settles something without saying so, like "tuesdays work for both of us", is offered with the mark "You said this, but did not word it as a decision". It never goes over unless you pick it by itself.
- "The AI said this and you never confirmed it" means that your next message was not a clear yes. "Okay. What about the price?" and "I guess" do not count. If you agreed two messages later, the mark is wrong, and you can still bring the decision over.
- If the assistant's message ends with a question, "yes" confirms what the question asks, not the rest of the message. A "yes" to more than three proposals at once confirms none of them.
- A quote proves that a sentence was said. It does not prove that a paraphrase is fair or that the claim is true.
- One sentence can hold two decisions. The offline reader keeps them together, so you bring both or neither.
- Contradictions are found by numbers, months, known either/or choices, yes against no, and a thing that one side rules out and the other uses. Contradictions in unrelated words, such as "nobody types anything" and "everyone enters a phone number", are missed. "Contradictions settled" means the detected ones.
- **Relies on** looks for a word that first came up in an earlier decision and that the other chat has never used, and for sentences that open with "so", "then" or "since". It misses most other dependencies and can name one that does not matter. It never blocks a merge.
- A later decision retires the earlier one it contradicts, using the same rules. A wrong match can hide a decision that still holds; the retired one is shown after "Was". A proposal of the assistant never retires a decision of yours.
- Coding sessions get stricter rules than ordinary chats, because everyday talk there looks like decisions. They are not part of the measured chats.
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

- Chats that a model read are read again by the offline reader after an import, and after new messages.
- Imported merges count as delivered, because the live session on the first computer already has them.
- Decisions you left out and undone merges are listed in the file, but do not come back as entries in the history.
- Token counts are estimates: characters divided by four.
