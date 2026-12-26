# Competitor comparison

Checked on 23 December 2026 from each project's README, changelog and GitHub page. The READMEs of CaudalFlow, Forky, Mnemosyne, memoir, memgit and MemForks were checked again on 25 December for branch comparison and bisect. None of these tools was installed or run, so "not documented" means exactly that. Star counts are from the same day.

## Verdict

Branching chats, drawing them as a graph, three-way merging, bisect, and "Git for AI memory" all exist already. ContextForge should not claim any of them as new.

The narrower gap: none of the projects below documents a merge that starts from ordinary exported chats, lets a person choose single claims beside their exact quotes, and refuses to finish while a detected contradiction is open. Nor does one let a person move single decisions in both directions between two branches of their own Claude or ChatGPT chats.

## Chat branching tools

| Project | Licence | Stars | Overlap | Merge method | Limits for our use |
|---|---|---|---|---|---|
| [CaudalFlow](https://github.com/caudal-labs/caudalflow) | MIT | 41 | Canvas, branch from any text, merge, many providers | A model receives every selected chat in full and writes one answer | No documented claim selection or contradiction review. Needs a model key for real use |
| [Node Map LLM UI](https://github.com/JakeStevenson/node-map-llm-ui) | MIT | 1 | Graph, branching, merge, token tracking, documents | Combines the full context of the selected branches | Needs a model endpoint. Last push March 2026 |
| [Synapse](https://github.com/Kylejeong2/synapse) | MIT | 66 | Forking, tree view, several providers | None documented | Needs Convex, Clerk and an OpenAI key |
| [Forky](https://github.com/ishandhanani/forky) | None shown | 38 | Graph, forks, three-way merge from the common ancestor | A model summarises both states; conflicts are reported and the model may ask about them | With no licence, its code should not be reused. The article link in the brief returned "Not found" and had no archived copy, so this row uses the repository |
| [ctk](https://github.com/queelius/ctk) | MIT | 28 | Imports Claude, ChatGPT, Gemini and Copilot chats; tree operations; export | Merges databases, not claims | Strong importer. A possible source of format support |

## Agent memory tools

| Project | Licence | Stars | Overlap | Difference |
|---|---|---|---|---|
| [Mnemosyne](https://github.com/Nabzx/mnemosyne) | Apache 2.0 | 17 | **The closest rival.** Commits, branches, diff, merge, blame, bisect, conflict objects, and early `contradicts`, `approve` and `reject` commands | Built for agent developers (Rust core, command line, Python) and works on facts an agent stores, not on chats. Its `bisect` looks for a value you name; ContextForge shows the plan at each point and asks the person. `contradicts` compares two named items and never blocks a merge. Its notes describe the review step and the visual conflict page as early spikes; both are on its roadmap |
| [memoir](https://github.com/zhangfengcdt/memoir) | Apache 2.0 | 656 | Versioned memory with branch, merge, rollback and blame; plugins for coding agents | Agent-first. The README does not describe claim review by a person |
| [MemForks](https://github.com/memforks-dev/memforks) | Apache 2.0 per its README | 105 | Memory branches, merge policies, provenance | Merges are governed on a blockchain |
| [memgit](https://github.com/code4161/memgit) | MIT | 7 | Memory shared across tools, checkpoints, rollback, three-way merge | Conflicts resolve to the newest version. Sells sync at $12 a month or $99 a year |

## Tools that read Claude Code and Codex sessions

Checked on 25 December 2026. Reading both tools' files is not new either.

| Project | What it does | Difference |
|---|---|---|
| [Cross-Agent Sync](https://github.com/AntreasAntoniou/cross-agent-sync) (MIT) | Finds local sessions of both tools, collects excerpts, and keeps a shared `PROGRESS.md` in the project | An agent or person writes the summary. Its README says it does not judge the conversations and does not notify a running agent |
| [forklane](https://www.reddit.com/r/ClaudeAI/comments/1v1ou9y/i_built_forklane_fork_a_live_claude_code_session/) | Forks a live Claude Code session to Codex in a Git worktree and merges the work back | From its announcement, it merges files, not decisions |
| [cct](https://github.com/openai/codex/discussions/28590) | Moves whole session files between computers | Transfer only |
| [Contextify](https://contextify.sh) | Watches and searches transcripts of both tools on a Mac | No merge mentioned in its announcement |

None of these describes choosing single decisions with their quotes, replacing the old decision, and delivering the result to the open session after approval. Only the first README was read in full; the others were checked from their announcements.

## How to connect: options considered

| Option | Verdict |
|---|---|
| Edit session files | Rejected. The format is internal, and [broken parent links have stopped sessions from resuming](https://github.com/anthropics/claude-code/issues/40319) |
| `claude --resume` or `codex queue` with the update as a message | Works, but starts a turn and a second writer on the same session |
| `SessionStart` hook | Runs only when a session starts, and its text is [reported lost in forked sessions](https://github.com/anthropics/claude-code/issues/93458) |
| CLAUDE.md or AGENTS.md | Reaches every session in the project, not the one that needs the update |
| **`UserPromptSubmit` hook** | **Chosen.** Documented by [Claude Code](https://code.claude.com/docs/en/hooks) and [Codex](https://learn.chatgpt.com/docs/hooks) with the same output format, names the session, and works in the middle of a conversation |
| **Plugin with commands and an MCP server** | **Chosen for `/merge`.** Both tools install one from a repository. The tool's answer is already in the open chat, so nothing needs delivering |

## Other providers

Checked on 26 December 2026. Only documented exports count; anything that needs private APIs or app internals was left out.

| Tool | Documented way out | Decision |
|---|---|---|
| Gemini CLI | [`/chat share file.json` or `file.md`](https://geminicli.com/docs/reference/commands/) | **Added.** The format was read from [its export code](https://github.com/google-gemini/gemini-cli/blob/main/packages/cli/src/ui/utils/historyExportUtils.ts), and tool calls and private reasoning are left out |
| OpenCode | `opencode session export <id>` | Waiting. The JSON shape is not documented, and the command was renamed from `opencode export` |

## One interface for models

Checked on 26 December 2026. The question was how to let a model read a chat without tying ContextForge to a provider or a paid key.

| Way | Finding | Decision |
|---|---|---|
| A library for each provider | Adds packages, keys and upkeep | No |
| The OpenAI chat format with a JSON schema | Documented by [Ollama](https://docs.ollama.com/capabilities/structured-outputs), [LM Studio](https://lmstudio.ai/docs/developer/openai-compat/structured-output) and [llama.cpp](https://llama.app/docs/api), which all run on the person's own computer. llama.cpp documents the schema in a slightly different place | An example, not a dependency. It also puts the schema into the prompt |
| **A command with JSON in and out** | **Works with all of the above, with Claude Code and with a few lines of any language** | **Chosen**, see [model readers](readers.md) |

## What came from Mnemosyne

Ideas only; no code was copied. Its MCP tools include `why`, `recall_at` and `when_did`. `/bisect` answers the same kind of question for chats. Its `inbox` and `approve` commands use the same split as `/merge`: the agent proposes and a person approves. Its merge can also settle a conflict with the original value or a new one, which ContextForge does not offer yet.

## Research and platforms

- **[ContextBranch](https://arxiv.org/abs/2512.13914)** (Nanjundappa and Maaheshwari, December 2025) defines checkpoint, branch, switch and inject. Across 30 software scenarios, branching cut context by 58.1% and raised response quality by 2.5%. This supports isolating branches. It does not test merging claims or handling contradictions.
- **ChatGPT** can branch a conversation into a new chat. **Claude** has [chat search and memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context), and Anthropic describes an experimental way to move memory between AI services. Basic branching and memory transfer are therefore poor things to sell.
- **[Claude Code issue 32631](https://github.com/anthropics/claude-code/issues/32631)** asks for the "return path": bringing conclusions back from a fork. It is open, with 49 thumbs-up and 12 comments on 25 December 2026. An earlier request, [10370](https://github.com/anthropics/claude-code/issues/10370), was closed as not planned. Claude Code documents `/branch`, `/fork` and `/subtask` but no `/merge`. That shows interest, though not willingness to pay, and Anthropic could add its own.

## Differentiation

> ContextForge is a review step for AI conversations. You see each claim, its quote and what it contradicts before it enters your next context.

| Choice | Why it matters |
|---|---|
| Starts from ordinary chat exports | Works for people who do not build agents |
| An approved decision reaches the open Claude Code or Codex session | The return trip from a fork needs no copying |
| Decisions move both ways between a chat and its branch | A side idea can feed the main plan, and the reverse, without merging everything |
| Bisect asks a person about the whole plan | Works when a plan feels wrong but nobody knows which decision caused it |
| Selection by topic or single memory | One good finding can move without its whole chat |
| A contradiction appears even if only one side was picked | Prevents quietly dropping the opposing view |
| Losing options stay on record, with sources | The next model knows what was already rejected |
| Approval is tied to the exact text shown | What you read is what gets saved |

This lead is thin. Mnemosyne or a platform could add the same review step, so the advantage has to come from detection quality and from the workflow around it.
