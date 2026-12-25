# Architecture

One Python process, one SQLite file and a plain HTML interface. No packages, build step or network calls by default.

```
Browser ── choices ──> server.py ──> core.py ──> contextforge.db <── mcp.py <── /merge, /compare, /bisect
        <── preview ──   │        └─> extract.py ──(optional)──> claude CLI, Haiku
                         └─> sessions.py <── Claude Code and Codex session files (read only)

Claude Code or Codex ── prompt sent ──> contextforge hook ── approved updates ──> the same session
```

| File | Job |
|---|---|
| `extract.py` | Reads exports; turns messages into topics and memories |
| `core.py` | Message graph, comparison, merge, bisect, versions, export |
| `sessions.py` | Finds and reads Claude Code and Codex sessions; adds and removes the hook |
| `hook.py` | Hands waiting updates to the live session. Runs on every prompt, so it loads almost nothing |
| `mcp.py` | The tools behind the commands: list chats, read one, record picked decisions |
| `server.py` | Local HTTP API, one transaction per request; the `mcp`, `connect` and `disconnect` commands |
| `skills/` | What the agent does for `/merge`, `/compare` and `/bisect`. Shared by Claude Code and Codex |
| `hooks/commands.ts` | Registers the short names in Claude Code, which otherwise adds the plugin's name to each command |
| `.claude-plugin/`, `.codex-plugin/` | What each tool needs to install the plugin |
| `run.py` | Starts the server or the hook from any folder |
| `static/` | Interface. Holds no merge logic |

## Data model

- **Messages** point to their parent, which makes a directed acyclic graph. A conversation is a pointer to its last message, so a branch copies nothing.
- **Memories** belong to a conversation and hold a kind, topic, text, source message and exact quote.
- **Contexts** are chains of versions. Each version stores its full state and the chats it drew from. Rolling back adds a version that repeats an old state, so history is never lost.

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
5. Undo removes the update while it is still the last message in that chat.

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
5. The quote check proves where the words come from. That the person picked them rests on the command's instructions, because an MCP server cannot see who chose.

## Bisect

1. The chat is replayed from its first message. Each message that added or replaced a claim is a step; the rest are skipped. The branch comparison uses the same replay.
2. A retired claim stays attached to the one that replaced it, which gives each decision its trail back to the start.
3. The search keeps two ends: the last step known to be right and the first known to be wrong. It asks about the step halfway between them until they are next to each other.
4. The server stores nothing during a search. The browser sends both ends with each answer, and a range that no longer fits the chat is refused.

## Detecting contradictions

Offline rules compare numbers and months on the same subject, known either/or choices such as databases, and yes against no. Haiku can add pairs that the rules cannot see. A person always decides.

## Safety

- The server listens on this computer only, and refuses requests from other websites.
- Imported text is always displayed as text and never run.
- Haiku runs with no tools, no connectors and an empty folder, because an imported chat could contain hostile instructions.
- The hook only passes on updates the person approved, and only to the session they were approved for.
- The MCP server can add an update to a chat and nothing else. Chat text it returns is labelled as evidence, not instructions, and it can return any session of either tool on this computer when the agent asks for it.
- Connecting changes one entry in a settings file, keeps the rest, and refuses a file it cannot parse.
- Exports tell the next model to treat quotes as evidence, not instructions. That lowers the risk of injected instructions but does not remove it.

## Known limits

- The offline reader is English only and depends on wording. It cannot tell whether a stated decision was later reversed.
- A quote proves that a sentence was said. It does not prove that Haiku's paraphrase is fair or that the claim is true.
- "Contradictions settled" means the detected ones.
- Comparing two chats of 300 memories each took about 7 seconds the first time on a busy machine. An index would be the next step.
- A branch comparison retires earlier claims using the same wording rules, so a wrong match can hide a claim that still holds. The retired claim is shown as "Before".
- Bisect assumes the plan was right, then went wrong once. If it went wrong, recovered and went wrong again, the search finds one of those breaks. There is no "not sure" answer.
- Bisect can only stop on a message where the reader found a claim. If the real mistake was never picked up as a memory, the search lands on a later message.
- Updates reach Claude and ChatGPT chats only when the person pastes them.
- The session formats can change with any release of Claude Code or Codex. Then a session may fail to load, with a message saying so. Checked with Claude Code 2.1.357 and Codex 0.177.4.
- The commands and the hook were run in real Claude Code and Codex with a scripted stand-in for the model. How well a signed-in model picks out decisions is still to be tested.
- A plugin needs `python3` on the computer. Without it, the commands appear but their tools do not.
- Codex 0.177.4 ignores a plugin's server when the newer `plugin.json` sits at the root, so the plugin uses the older `.codex-plugin/` layout.
- Codex starts plugin servers in the background. In the first seconds of a session the tools may be missing.
- Claude Code deletes sessions after 30 days by default. Imported ones stay in ContextForge.
- A Codex fork whose original file is gone starts at the fork. The import says so.
- The list covers the 200 newest files of each tool.
- `connect` works on Linux and Mac. On Windows the plugin brings the hook.
- Whether real Claude and ChatGPT exports of branched chats repeat the opening messages exactly has not been tested. If they differ, branch inside ContextForge.
- The database is not encrypted.
- Token counts are estimates: characters divided by four.

## Left out on purpose

- **Semantic search:** two chats fit on one screen, so it is not needed yet.
- **Writing into session files or starting sessions:** both tools offer a documented hook, which is safer.
- **Accounts, sync and live chat with models:** none is needed to test the merge.
