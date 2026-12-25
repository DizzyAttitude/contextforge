# ContextForge

Branch an AI conversation, see what each side decided since, and move single decisions either way. Every claim is tied to an exact quote.

![Comparing a chat with its branch](docs/branches.jpg)

## Install

**1. Python.** You need Python 3.9 or newer. Check with `python3 --version`. If it is missing:

| Computer | Line to run |
|---|---|
| Windows | `winget install 9NQ7512CXL7T`, then `py install 3` |
| Mac | `xcode-select --install` |
| Ubuntu, Debian | `sudo apt install python3` |
| Fedora | `sudo dnf install python3` |

**2. The plugin.**

Claude Code, typed in a session:

```
/plugin install contextforge --marketplace DizzyAttitude/contextforge
```

Codex, in a terminal:

```bash
codex plugin marketplace add DizzyAttitude/contextforge
```

```bash
codex plugin add contextforge@contextforge
```

**3. Start a new session** and type `/merge`. In Codex, also open `/hooks` once and trust the ContextForge hook. Without that, decisions sent from another chat do not arrive.

There is no account, key or service. Everything stays on your computer.

To remove it: `claude plugin uninstall contextforge@contextforge` or `codex plugin remove contextforge@contextforge`.

## Use it inside Claude Code or Codex

```
main chat ──●──●──●─────────────●  /merge  ──●  carries on with the decisions you picked
                  \             ↑
      /branch      ●──●──●───────┘
                   strategy A
```

| Type | What happens |
|---|---|
| `/branch` | Built into Claude Code: copies the chat so you can try another direction |
| `/merge` | Lists what the branch decided that this chat does not have. You pick, and only those come over |
| `/compare` | Shows both sides in one table. Changes nothing |
| `/bisect` | Finds the message where the plan went wrong |

Add a name to use a chat that is not a branch, including one from the other tool: `/merge pricing chat`. The picked decisions arrive in the open chat at once, with nothing to paste. The other direction works too: "send this decision to the strategy A branch".

If another plugin already uses a short name, type `/contextforge:merge`. In Codex, type `$contextforge:merge`, or just ask it to merge the other chat.

## Use it in the browser

The commands need no web page. It is there if you want to see branches side by side or merge chats exported from Claude and ChatGPT. From a copy of this repository:

```bash
python3 -m contextforge
```

Open http://127.0.0.1:4173 and choose **Open the branch demo**. The page and the commands share one file, `~/.contextforge/contextforge.db`; delete it to start over.


## Two branches of one chat

1. Split a chat at any message, or import two exports that begin with the same messages. ContextForge finds the point where they part.
2. See only what each side decided since then, next to what it replaced.
3. Tick memories to bring them to the other chat. You can send updates both ways at once.
4. If only one side changed a decision, the update replaces the old one. If both did, you pick one, keep both, or leave the branches different.
5. Preview the exact update, approve it, and undo it until the next message is added.
6. In Claude Code and Codex the update can arrive by itself (see the next section). For Claude and ChatGPT chats, paste it into the live chat.

## Claude Code and Codex sessions

![A Claude Code session next to its fork, with an update on its way](docs/sessions.jpg)

```
~/.claude/projects  ─┐  read only                 you approve       with your next message
                     ├──────────> ContextForge ──────────────> hook ──────────────> live session
~/.codex/sessions   ─┘
```

1. Choose **Add a chat**. ContextForge lists the sessions on this computer by title, project and age, and imports the ones you pick.
2. Sessions made with `/branch`, `/fork` or `--fork-session` keep the message ids they copied, so they connect as branches at the exact message where they split.
3. New messages are read when you return to the page, or when you choose **Check for new messages**. If you rewind a session, the path you left stays as its own branch.
4. An approved update reaches the open session together with your next message. You can undo it until it has been delivered.

The plugin does step 4 by itself. Without the plugin, choose **Connect your tools** once, or run `python3 -m contextforge connect`. That adds one `UserPromptSubmit` hook to `~/.claude/settings.json` or `~/.codex/hooks.json`, after saving a copy of the file. `python3 -m contextforge disconnect` removes it.

If you paste an update by hand and connect afterwards, the session receives that update a second time.

**What is shared:** the words you and the assistant wrote. Tool calls, file contents, hidden thinking and the model's internal state are not read or moved. Session files are never changed.

## Bisect: find where a plan went wrong

![The message that broke the plan](docs/bisect.jpg)

1. Open **Bisect** to see every decision that changed, with each value it had and the message that changed it.
2. Choose **Find the message**. ContextForge shows the plan as it stood halfway through the chat, and you answer "Still right" or "Already wrong".
3. Each answer halves what is left. A chat with 60 plan changes takes at most 6 answers.
4. When it finds the message, branch from just before it, then bring back the later decisions you still want.

The search can also land on an update that came from another branch, and it names the chat and message behind it.

## Two separate chats

![Settling a contradiction](docs/merge.jpg)

1. Imports Claude and ChatGPT data exports, Markdown handoffs and pasted chats.
2. Splits each chat into a summary, topics and single memories. Every memory quotes its source message.
3. Lets you tick a topic or individual memories from two chats.
4. Stops the merge until each detected contradiction is settled, even if you ticked only one side.
5. Shows the exact resulting text. If anything changes before you approve, the approval is refused.
6. Records each merge as a version you can roll back to.
7. Exports with quotes, short, for Claude, or as JSON.

Branch any chat from the graph or the reader. ContextForge does not chat with a model: continue in Claude or ChatGPT, then paste the new messages into the branch.

## Readers

The offline reader is the default. It follows wording rules, so it finds plainly stated decisions and misses implied ones.

**Summarise with Haiku** is optional and needs Claude Code installed and signed in (`claude`, then sign in). It sends that chat to Anthropic and counts towards your Claude usage. Haiku runs with all tools off, and any memory whose quote is not in the chat word for word is dropped.

## Development

```bash
python3 -m unittest discover -s tests
```

`tests/live/` installs the plugin into throwaway folders and runs the whole merge in real Claude Code and Codex, with a script in place of the model. GitHub runs all of it on Windows, Mac and Linux.

- [Architecture and known limits](docs/architecture.md)
- [Comparison with similar projects](docs/research.md)

MIT licence. The demo chats are synthetic. The Gabarito typeface is bundled under the SIL Open Font License.
