# ContextForge

Version control for AI conversations. Try an idea in its own chat, see what each chat decided since they split, and bring over only the decisions you want. Every one keeps its exact quote.

![Two chats side by side, with three decisions crossing from one to the other](docs/branches.jpg)

[Watch the 90-second demo](docs/demo.mp4), or try it now with made-up chats. You need a copy of this repository and Python 3.9 or newer, nothing else:

```bash
python3 -m contextforge demo
```

Your browser opens with a guided tour. The demo uses a temporary database and leaves nothing behind when you stop it with Ctrl+C.

## Install

**1. Python.** Check with `python3 --version`. If it is missing or older than 3.9:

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

**To update:** `claude plugin update contextforge@contextforge`, or in Codex run `codex plugin add contextforge@contextforge` again. Your stored chats carry over from version 0.1.

**To remove it:** `claude plugin uninstall contextforge@contextforge` or `codex plugin remove contextforge@contextforge`.

There is no account, key or service. What ContextForge stores stays on your computer.

## In Claude Code or Codex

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

Add a name to use a chat that is not a branch, including one from the other tool: `/merge pricing chat`. The other direction works too: "send this decision to the strategy A branch".

If a decision contradicts the open chat, the merge is refused until you have said which one stands. To list the decisions, the assistant reads the other chat, so its text goes to Claude or Codex like any other message.

If another plugin already uses a short name, type `/contextforge:merge`. In Codex, type `$contextforge:merge`, or just ask it to merge the other chat.

## In the browser

```bash
python3 -m contextforge
```

Open http://127.0.0.1:4173. The page and the commands share one file, `~/.contextforge/contextforge.db`; delete it to start over.

### Map

![The branches of a project as lines, with a merge going back into the main chat](docs/map.jpg)

Chats are grouped by project, with branches below the chat they came from. The map draws each chat as a line and shows only the messages that changed the plan. A merge is a line going back in. Search finds chats and single decisions.

### Review

1. **Decided differently** comes first: both chats changed the same thing. Pick a side, keep both, or leave them different.
2. Below that, what only one chat decided, next to what the other chat holds now. You see what a decision would replace before you pick it.
3. **Relies on** warns you when a decision needs another one that the receiving chat has never heard of. Bring it too, or leave it out and the update says so.
4. Something only the AI said, which you never clearly confirmed, is marked. So is a question that is still open, and an answer of yours that was not worded as a decision. None of them goes over unless you pick it by hand.
5. The preview shows the plan before and after, and the exact message. If a chat changes in the meantime, nothing is written and you review again.

It works from the keyboard: `↑` `↓` to move, `←` `→` to bring a decision to that side, `B` to keep both, `X` to leave out, `Enter` for the source, `P` to preview. `?` lists all keys.

In Claude Code and Codex, the update reaches the open session with your next message. For Claude, ChatGPT and Gemini chats, copy it and paste it in.

### History

Every merge, every undo and every decision you left out, with its sources. You can undo a merge until the next message is added or the live session has received it. The record of it stays.

### Bisect

![Decisions that changed, with every value they had](docs/bisect.jpg)

When a plan feels wrong and you don't know since when: ContextForge shows the plan as it stood halfway through the chat, and you answer "Still right" or "Already wrong". A chat with 60 plan changes takes at most 6 answers. Then branch from just before that message and bring back the later decisions you still want.

### Two separate chats

![Settling a contradiction between two chats](docs/merge.jpg)

Chats that share no beginning are collected into a context of their own. The merge waits until each detected contradiction is settled, even if you ticked only one side. Every version is kept, and you can roll back.

## Chats it can read

| From | How |
|---|---|
| Claude Code, Codex | **Add chats** lists the sessions on this computer. Forks connect at the exact message where they split |
| Claude, ChatGPT | The official data export (`conversations.json`) |
| Gemini CLI | `/chat share chat.json` or `/chat share chat.md` |
| Anything else | Pasted text with `User:` and `Assistant:` lines, or a Markdown handoff |

ContextForge reads session files and never changes them.

## Taking context with you

**Export** gives you what a chat has decided, with quotes and message numbers:

| Format | Use it for |
|---|---|
| Markdown, Short, Claude | Pasting into a new chat in any tool |
| JSON | Other programs. Every decision names its chat, message, speaker and quote |
| Whole project | Another computer. Import the file there, and branches, merges and sources are back |

The [JSON format](docs/format.md) is documented. An imported file is checked: if a quote is not in the message it names, the whole file is refused.

## How it finds decisions

In the browser, offline rules read the chats. They need no model and send nothing. On [32 annotated test chats](evals/README.md), measured on the part that was not used for tuning:

| | 0.1.0 | 0.2.0 |
|---|---|---|
| Decisions you can see and pick | 20% | 83% |
| Decisions shown as decided | 13% | 52% |
| Of what is shown as decided, how much is right | 44% | 97% |
| Contradictions found | 0 of 9 | 1 of 9 |

So the rules seldom claim something false, but they miss some decisions and most contradictions that are put in unrelated words. The test chats are invented, short and in English; expect less on long real ones.

**A model can read a chat instead**, and it is always optional. ContextForge works with any command that takes JSON and returns JSON: Haiku through Claude Code, a model on your own computer, or your own script. It found 97% of the decisions in the same test, and reported more false ones. Each quote and each "you agreed" is checked against the messages first. See [model readers](docs/readers.md).
## More

- [Compatibility report](docs/compatibility.md) and [known limits](docs/limits.md)
- [Changelog](CHANGELOG.md)
- [How well it finds decisions](evals/README.md), with the annotated chats
- [Model readers](docs/readers.md)
- [Architecture](docs/architecture.md)
- [Comparison with similar projects](docs/research.md)
- [The three interface concepts](docs/concepts/README.md)

**Development.** Run the tests with:

```bash
python3 -m unittest discover -s tests
```

`tests/live/` installs the plugin into throwaway folders and runs the whole merge in real Claude Code and Codex, with a script in place of the model. `node tests/live/browser.mjs` goes through the browser journey in real Chrome. GitHub runs the tests on Windows, Mac and Linux.

MIT licence. The demo chats are synthetic. The Gabarito typeface is bundled under the SIL Open Font License.
