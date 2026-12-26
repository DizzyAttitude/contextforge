# Architecture

One Python process, one SQLite file and a plain HTML interface. No packages, build step or network calls by default.

```
Browser ── choices ──> server.py ──> core.py ──> contextforge.db <── mcp.py <── /merge, /compare, /bisect
        <── preview ──   │        └─> extract.py (offline rules), or reader.py ──(optional)──> any model
                         └─> sessions.py <── Claude Code and Codex session files (read only)

Claude Code or Codex ── prompt sent ──> contextforge hook ── approved updates ──> the same session
```

| File | Job |
|---|---|
| `extract.py` | Reads exports; finds decisions with offline rules |
| `reader.py` | Optional: hands a chat to a model through one small [interface](readers.md) and checks the answer |
| `core.py` | Message graph, comparison, dependencies, merge, history, bisect, versions |
| `portable.py` | Markdown and JSON export of a chat; export and import of a whole project ([format](format.md)) |
| `sessions.py` | Finds and reads Claude Code and Codex sessions; adds and removes the hook |
| `hook.py` | Hands waiting updates to the live session. Runs on every prompt, so it loads almost nothing |
| `mcp.py` | The tools behind the commands: list chats, read one, record picked decisions |
| `server.py` | Local HTTP API, one transaction per request; the `mcp`, `connect` and `disconnect` commands |
| `skills/` | What the agent does for `/merge`, `/compare` and `/bisect`. Shared by Claude Code and Codex |
| `hooks/commands.ts` | Registers the short names in Claude Code, which otherwise adds the plugin's name to each command |
| `.claude-plugin/`, `.codex-plugin/` | What each tool needs to install the plugin |
| `run.py` | Starts the server or the hook from any folder |
| `static/` | Interface: `views.js` draws, `app.js` holds state, actions and keys. No merge logic |

## Data model

- **Messages** point to their parent, which makes a directed acyclic graph. A conversation is a pointer to its last message, so a branch copies nothing.
- **Memories** belong to a conversation and hold a kind, topic, text, source message and exact quote.
- **Evidence** holds, for a proposal of the assistant, the message and words with which the person agreed. It also marks answers that are not worded as a decision.
- **Contexts** are chains of versions. Each version stores its full state and the chats it drew from. Rolling back adds a version that repeats an old state, so history is never lost.
- **Events** record every merge and undo with their decisions and quotes. They are only added, never changed, and they outlive the chats they came from.
- **Left out** holds the decisions a person looked at and did not want in the other chat, so they are not offered as new again.

New versions only add tables, or columns that older versions ignore, so two versions can use one database.

## Merge

1. Matching claims from both chats and the current context are grouped. A message shared by two branches counts as one source.
2. Contradictions between groups are listed.
3. The person's selection and choices produce an exact new state and a hash of it.
4. Approval sends the hash back. The server recomputes it and refuses if the context, selection or choices have changed, or if a contradiction is open.

The code that builds the preview also writes the export, and a test checks that both are identical.

## Updates between branches

1. The fork is the last message both paths share. Importing a chat reuses stored messages while its opening matches, so exported branches connect without extra steps.
2. For each side, a later claim retires the earlier one it contradicts. What is left is that side's current position.
3. A claim replaces its counterpart on the other side if that side left it unchanged since the fork. If both sides changed it, it is shown as a difference for the person to decide.
4. An approved update is one new message on the receiving branch. It carries the memories with their original quotes and lists what they replace, so nothing older is edited. Both directions are written in one transaction.
   The server refuses it while a picked decision contradicts the other chat, or was only said by the assistant, unless the person picked that one by itself.
5. Undo removes the update while it is still the last message in that chat.

### Dependencies

A decision relies on an earlier one if it uses a word that first came up there and that the receiving chat has never used. "We'll launch in February, because QR codes need no wiring" relies on "We'll put a printed QR code on every desk". Common words are ignored. A decision that opens with "so", "then" or "since" relies on the one just before it. A model reader can add links in other words. If the person leaves the earlier decision out, the update says so.

### Confirmed or not

A claim in an assistant's message counts as confirmed only if the person's next message is a clear yes, and those words are kept as evidence. "Okay" followed by a question, a condition or a doubt is not a clear yes. If the assistant's message ends with a question, the yes belongs to that question. What the person wrote counts, except leanings ("probably"), sentences that were cut off, and open questions. A person's answer that is not worded as a decision is offered with a mark.

The summary of a chat is its first three confirmed decisions that still stand, word for word. No model writes it.

## The map

The server returns only the messages that changed the plan, for each chat from its split onwards. The page draws one row per message and one line per chat. A line ends at its last message or at the last merge that leaves it, and its column is then free for the next branch. Chats with more than 14 such messages show the first and last ones, with the rest folded.

## Claude Code and Codex sessions

Both tools keep each conversation as a file with one JSON record per line. Neither vendor documents the format as stable, so unknown records are skipped.

| | Claude Code | Codex |
|---|---|---|
| Files | `~/.claude/projects/<folder>/<session>.jsonl` | `~/.codex/sessions/<date>/rollout-…-<id>.jsonl` |
| Order | Each record names its parent, so rewound paths can be told apart | Position in the file |
| A fork | A new file that copies the earlier messages with the same ids | A new file that points to a position in the old one |
| What counts as said | The person's prompts and the reply that ends each turn | `UserMessage` and `AgentMessage` items, without commentary |

1. **Listing** reads 300 KB from each end of a file, enough for its title and first prompt. The rest is read only when the person picks the session.
2. **Reading** follows parents back from the last message. After a compaction it continues into the earlier messages, not the summary. If the file's link back is missing, it uses the last message before the compaction.
3. **Identity.** Messages keep their own ids (hashed), so two sessions that share ids are branches of each other. Known sessions are read before new ones, so a later fork inherits the updates its origin was given.
4. **Memories.** In a session, the assistant's replies count only for decisions, rejections and open questions. In a sample of 61 real sessions, status lines with numbers made up about four fifths of everything the reader found.
5. **Handing back.** A session file is never edited: the tools own the format, and a wrong parent link can stop a session from resuming. When the person sends a prompt, the tool runs `contextforge hook` with its session id. The hook prints the waiting updates once and marks them delivered. Any problem means no output, so it cannot block a prompt.
6. A pasted or delivered update is not read back as a new decision.

## Merging from inside a session

```
/merge ─> chats ─────> read_chat ─────> list with quotes ─────> merge ─────> update text
          finds the    the agent reads  the person picks        checks each   the agent goes
          fork point   what was said                            quote, saves  on with it
```

1. The agent reads the other chat itself, so it also finds decisions that the offline rules miss. This uses the person's own Claude or Codex plan; there is no extra key or service.
2. `merge` refuses the whole update if one quote is not in the named message word for word, and it returns the update as its answer. The open chat has it at once, so the hook does not deliver it again.
3. For the other direction, the update waits for the other chat's next message and the hook hands it over.
4. The session is found by the id that Claude Code puts into the command and that Codex sends with each call.
5. If a decision contradicts one that stands in the receiving chat, `merge` refuses until the call says what it replaces, or that both stand.
6. The quote check proves where the words come from. That the person picked them rests on the command's instructions, because an MCP server cannot see who chose.

## Bisect

1. The chat is replayed from its first message. Each message that added or replaced a claim is a step; the rest are skipped. The branch comparison uses the same replay.
2. A retired claim stays attached to the one that replaced it, which gives each decision its trail back to the start.
3. The search keeps two ends: the last step known to be right and the first known to be wrong. It asks about the step halfway between them until they are next to each other.
4. The server stores nothing during a search. The browser sends both ends with each answer, and a range that no longer fits the chat is refused.

## Detecting contradictions

Offline rules compare numbers and months on the same subject, known either/or choices such as databases, yes against no, and a thing that one side rules out and the other uses. Inside one chat, a decision also ends when the person names it and changes course ("no to WordPress, let's switch to Google Sites"). A proposal of the assistant never ends a decision of the person. A model can add pairs that the rules cannot see. A person always decides.

How well this works is [measured on annotated chats](../evals/README.md), and the tests fail if it gets worse.

## Safety

- The server listens on this computer only, and refuses requests from other websites.
- Imported text is always displayed as text and never run.
- An imported project file is not trusted: message ids, links and quotes are checked, and one failure refuses the whole file.
- What a model returns is checked against the messages before it is stored ([what is checked](readers.md#what-contextforge-checks)). The command for a model can only be set where ContextForge is started, never from the page.
- Haiku runs with no tools, no connectors and an empty folder, because an imported chat could contain hostile instructions.
- The hook only passes on updates the person approved, and only to the session they were approved for.
- The MCP server can add an update to a chat and nothing else. Chat text it returns is labelled as evidence, not instructions, and it can return any session of either tool on this computer when the agent asks for it.
- Connecting changes one entry in a settings file, keeps the rest, and refuses a file it cannot parse.
- Exports tell the next model to treat quotes as evidence, not instructions. That lowers the risk of injected instructions but does not remove it.

## Known limits

See [Known limits](limits.md) and the [compatibility report](compatibility.md).

## Left out on purpose

- **Semantic search:** two chats fit on one screen, so it is not needed yet.
- **Writing into session files or starting sessions:** both tools offer a documented hook, which is safer.
- **Accounts, sync and live chat with models:** none is needed to test the merge.
