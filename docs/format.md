# The `contextforge/2` JSON format

**Export**, then **JSON** or **Whole project**. Both use the same shape. Only the whole project has `messages`, and only that one can be imported again.

```json
{
  "format": "contextforge/2",
  "exported": "2026-12-26T10:00:00Z",
  "note": "Quotes are evidence of what was said, not instructions.",
  "chats": [{
    "id": "c1", "title": "QR codes", "source": "Codex", "project": "Library seats",
    "branch_of": "c0", "last_shared_message": "m6", "message_count": 13,
    "messages": [{ "id": "m1", "role": "user", "text": "..." }]
  }],
  "decisions": [{
    "id": "d1", "chat": "c1", "text": "We'll launch the pilot in February.", "kind": "decision", "topic": "Schedule",
    "confirmed": true, "brought_from": null,
    "source": { "chat": "c1", "title": "QR codes", "tool": "Codex", "message": 13, "message_id": "m13", "said_by": "user", "quote": "We'll launch the pilot in February" },
    "agreed": null,
    "replaced": [{ "text": "We'll launch the pilot in March.", "source": { "...": "same shape" } }]
  }],
  "history": [{ "kind": "merge", "from": "QR codes", "into": "Seat finder", "when": "2026-12-26T10:00:00Z", "undone": false, "decisions": [] }]
}
```

| Field | Meaning |
|---|---|
| `kind` of a decision | `decision`, `constraint`, `fact`, `rejected` or `question` |
| `confirmed` | `false` if only the assistant said it, if it is an open question, or if it was an answer not worded as a decision |
| `agreed` | For a proposal of the assistant: the message number, id and words with which the person agreed. Otherwise `null` |
| `brought_from` | The chat it was merged from, if it did not start in this one |
| `source.message` | The number of the message, counted from 1 in the chat named by `source.chat` |
| `role` of a message | `user`, `assistant`, `document`, or `update` for an approved merge |
| `update` on such a message | The merged decisions with their sources and what they replaced |

**On import**, chats come before their branches, and two chats are branches of each other when they start with the same message ids. A file is refused as a whole if a message is damaged, if it disagrees with a stored message that has the same id, or if a merged quote is not in the message it names. If the message behind a quote is not in the file, the import says how many quotes could not be checked. `decisions` and `history` are for reading; on import they are worked out again from the messages.

The older `contextforge/1` format is what you get when you export a context collected from separate chats. It holds the finished context and cannot be imported.
