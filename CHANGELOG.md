# Changelog

## 0.2.0 (release candidate, 26 December 2026)

**Finding decisions, measured**
- 32 invented, annotated chats with expected results, written before the reader ran on them ([how and what](evals/README.md)).
- On chats that were not used for tuning, the offline reader now shows 83% of the decisions, up from 20%, and labels 52% as decided, up from 13%. 97% of those labels are right, up from 44%.
- Proposals that nobody confirmed are marked. Version 0.1.0 showed 9 of 18 as decided, this one none. "Okay. What about the price?" is not a yes.
- When you agreed to a proposal, your words are kept as evidence next to it.
- Answers that settle something without saying so are offered with a mark.
- A proposal of the assistant can no longer replace a decision of yours.
- Summaries are put together from decisions that still stand, word for word.
- Any model can do the reading through a small [command interface](docs/readers.md). It stays optional, and its answers are checked against the messages.

**Interface**
- New app: projects and search, a map of the branches, two chats facing each other, history, export, keyboard control and a phone layout.
- `python3 -m contextforge demo` opens a guided tour on invented chats and leaves nothing behind.

**Merging**
- Contradictions and unconfirmed claims must be settled one by one, in the app and in `/merge`.
- You see what a decision would replace and which earlier decision it relies on.
- Every merge, undo and left-out decision is kept in the history.

**Moving chats**
- Export as Markdown or JSON with sources, or move a whole project to another computer.
- Import of Gemini CLI chats. Duplicate, damaged and cut-off files are recognised.

**Upgrading**
- Databases from 0.1.0 keep working. Stored chats are read again once with the new rules, so some decisions, marks and summaries will change.
- "Summarise with Haiku" is now "Read with Haiku".

## 0.1.0 (25 December 2026)

First release: `/merge`, `/compare` and `/bisect` for Claude Code and Codex, and the local web page.
