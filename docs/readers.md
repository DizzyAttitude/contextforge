# Model readers

ContextForge finds decisions with offline rules. That is the default, it needs no model and it sends nothing anywhere.

A language model can do the reading instead. ContextForge is not tied to one: it runs a command, writes one JSON request to its input and reads one JSON answer from its output. The command can use a model on your computer, a coding tool or a web service.

| Reader | How to turn it on | Where the text goes |
|---|---|---|
| Offline rules | Always there | Nowhere |
| Haiku | Shown if Claude Code is installed. Needs you to be signed in | Anthropic, and it counts towards your Claude usage |
| A model server with the OpenAI chat format, such as Ollama, LM Studio or llama.cpp | [`examples/openai_compatible.py`](../examples/openai_compatible.py) | To the address you set. By default that is this computer |
| Your own command | `CONTEXTFORGE_READER` | Wherever your command sends it |

Nothing is sent until you choose **Read with …** for one chat and confirm. New messages in a chat are read with the offline rules again.

## Setting one up

For a model in Ollama on Mac or Linux, in the terminal that starts ContextForge:

```bash
export READER_MODEL=name-of-your-model
```

```bash
export CONTEXTFORGE_READER="python3 $PWD/examples/openai_compatible.py" CONTEXTFORGE_READER_NAME="Local model"
```

```bash
python3 -m contextforge
```

A command set this way is used instead of Haiku. It can only be set where ContextForge is started, never from the web page. It runs with your rights, so use only commands you trust.

## The request

```json
{
  "protocol": "contextforge-reader/1",
  "task": "read",
  "instructions": "You turn one AI conversation into separate claims ...",
  "schema": { "type": "object", "...": "the JSON schema of the answer" },
  "input": [{ "message": 1, "role": "user", "text": "..." }]
}
```

`task` is `read` for one chat or `compare` for the claims of two. A command does not have to know the tasks: pass `instructions` and `input` to the model, ask for output in the shape of `schema`, and print the JSON object as UTF-8. Exit with 0. Anything else counts as a failure and changes nothing. The limit is four minutes.

## The answer to `read`

```json
{ "claims": [{
  "kind": "decision", "status": "decided", "topic": "Reminders", "text": "A reminder goes out one hour before each booking.",
  "message": 8, "quote": "We'll send a reminder one hour before each booking.",
  "agreed_message": 9, "agreed_quote": "Yes please, do that.",
  "about": "reminder", "value": "one hour before", "replaces": [], "relies_on": [2]
}] }
```

`replaces` and `relies_on` are positions in the same list, counted from 1.

## What ContextForge checks

A model proposes, and the messages decide. None of this depends on the model being right:

| The model says | ContextForge |
|---|---|
| A quote that is not in the named message | Drops the claim |
| The person agreed to a proposal | Looks for the exact words in a later message of the person. Without them, or with words like "I guess", the claim stays marked as unconfirmed |
| Wording with a number or a name that the messages do not contain | Shows the quote instead of the wording |
| A summary | Does not ask for one. It is put together from decisions that still stand |

The checks cannot tell whether a paraphrase is fair. The quote is always next to it.

A chat can contain text that tries to give the model orders. Haiku therefore runs without tools, in an empty folder. If you write your own command, give the model no tools either.
