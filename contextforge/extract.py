"""Import chats, and read them into topics and memories with offline rules.

This is the default reader: deterministic, and it sends nothing anywhere. A model can do the reading instead, see reader.py.
Every memory quotes its source message word for word.
"""
import json
import re

NUM_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {
    "fifteen": "15", "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90"}
KINDS = ("decision", "constraint", "fact", "rejected", "question")


# ---------- import ----------

def parse_import(name, text):
    """Return [{title, source, messages: [{role, text}]}] from an export or a pasted chat."""
    stripped = clean(text)
    if not stripped:
        raise ValueError("The file is empty.")
    stem = re.sub(r"\.\w+$", "", name or "").replace("-", " ").replace("_", " ").strip()
    if stripped[0] in "[{":
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as e:
            raise ValueError(f"This looks like JSON but does not parse: {e.msg} at line {e.lineno}. The file may have been cut off.")
        except RecursionError:
            raise ValueError("This JSON is nested too deeply to be a chat export.")
        if isinstance(data, dict) and str(data.get("format")).startswith("contextforge/"):
            raise ValueError("This is a finished ContextForge context, not a chat. Paste it into a new conversation, or import the project file instead.")
        chats = _from_json(data, stem)
    else:
        chats = [_from_text(stripped, stem)]
    chats = [c for c in chats if c["messages"]]
    if not chats:
        raise ValueError("No messages found. Use a Claude or ChatGPT export, or text with 'User:' and 'Assistant:' lines.")
    return chats


def clean(text):
    """Text that is safe to store: no half characters, which some exports contain."""
    return text.encode("utf-8", "replace").decode("utf-8").replace("\0", "").strip() if isinstance(text, str) else ""


def _from_json(data, stem):
    if isinstance(data, list) and data and isinstance(data[0], dict) and "role" in data[0]:
        gemini = isinstance(data[0].get("parts"), list)  # /chat share in Gemini CLI writes a bare list of these
        data = {"title": stem, "messages": data, "source": "Gemini CLI" if gemini else None}
    out = []
    for c in data if isinstance(data, list) else [data]:
        if not isinstance(c, dict):
            continue
        title = str(c.get("name") or c.get("title") or stem or "Untitled chat")
        done = len(out)
        if isinstance(c.get("chat_messages"), list):
            out.append(_chat(title, "Claude", [(m.get("sender"), m.get("text") or _content(m.get("content"))) for m in c["chat_messages"] if isinstance(m, dict)]))
        elif isinstance(c.get("mapping"), dict):
            out.append(_chat(title, "ChatGPT", _chatgpt_path(c)))
        elif isinstance(c.get("messages"), list):
            out.append(_chat(title, str(c.get("source") or "Imported"), [(m.get("role"), _content(m.get("content") or m.get("text") or m.get("parts"))) for m in c["messages"] if isinstance(m, dict)]))
        if len(out) > done and clean(c.get("project")):
            out[-1]["project"] = clean(c["project"])[:100]
    return out


def _content(c):
    if isinstance(c, str):
        return c
    if isinstance(c, dict):
        if c.get("thought"):  # Gemini marks its private reasoning
            return ""
        return _content(c.get("parts") or c.get("text"))
    if isinstance(c, list):
        return "\n".join(filter(None, (_content(p) for p in c)))
    return ""


def _chatgpt_path(c):
    """Follow parents from the active node, so regenerated answers are not mixed in."""
    nodes, seen, path = {k: n for k, n in c["mapping"].items() if isinstance(n, dict)}, set(), []
    cur = c.get("current_node") or next((k for k, n in reversed(nodes.items()) if not n.get("children")), None)
    while cur in nodes and cur not in seen:
        seen.add(cur)
        m = nodes[cur].get("message")
        if isinstance(m, dict):
            path.append(((m["author"] if isinstance(m.get("author"), dict) else {}).get("role"), _content(m.get("content"))))
        cur = nodes[cur].get("parent")
    return path[::-1]


def _from_text(text, stem):
    turns = re.split(r"(?m)^## (USER|MODEL) (?:🧑‍💻|✨)\s*$", text)  # the Markdown that Gemini CLI writes
    if len(turns) > 2:
        return _chat(stem or "Gemini chat", "Gemini CLI", [(r, re.sub(r"\n+---\s*$", "", t)) for r, t in zip(turns[1::2], turns[2::2])
                                                           if not t.strip().startswith(("**Tool Command**", "**Tool Response**"))])
    parts = re.split(r"(?im)^\s*(?:#+\s*|\*\*)?(user|you|human|assistant|claude|chatgpt|ai)(?:\*\*)?\s*:\s*(?:\*\*)?", text)
    if len(parts) < 3:
        return _chat(stem or "Handoff", "Document", [("document", text)])
    return _chat(stem or "Pasted chat", "Pasted", list(zip(parts[1::2], parts[2::2])))


def _chat(title, source, pairs):
    msgs = []
    for role, text in pairs:
        role = str(role or "").lower()
        text = clean(text)
        if role in ("system", "tool") or not text or text.startswith("<session_context>"):
            continue
        role = "user" if role in ("user", "human", "you") else "document" if role == "document" else "assistant"
        msgs.append({"role": role, "text": text})
    return {"title": title[:300], "source": source[:60], "messages": msgs}


# ---------- offline reader ----------

TOPICS = {
    "Storage and sync": "database sqlite postgres postgresql mysql mongodb sync offline storage backup photo upload cache signal server queue",
    "Interface": "screen button form layout font colour color tap map interface design icon page list",
    "People": "student interview volunteer participant user people member teacher customer team respondent",
    "Schedule": "deadline launch february january march april date month pilot schedule milestone semester",
    "Cost": "cost price budget rupee rupees free paid spend hosting inr dollar",
    "Privacy": "privacy consent gps personal delete encrypt anonymous",
    "Code": "react vue svelte python typescript framework api library test deploy flutter kotlin pwa",
}
TOPICS = {k: set(v.split()) for k, v in TOPICS.items()}

CUES = [
    ("rejected", r"\b(ruled? out|rejected|decided against|not going (?:to|with)|won't use|dropped the)\b"),
    ("question", r"\b(still open|open question|undecided|not sure (?:yet|whether|if)|need to find out|to be decided)\b"),
    ("decision", r"\b(decided|decision|we'll|we will|let's (?:use|go|keep|make|store|launch)|going with|go with|agreed|settled on|final choice)\b"),
    ("constraint", r"\b(must|cannot|can't|has to|have to|needs? to|at most|at least|no more than|limit(?:ed)? to|required?|only allowed|deadline)\b"),
    ("fact", r"(\d|\b(found|measured|told us|reported|showed|observed|currently|already)\b)"),
]
CUES = [(k, re.compile(p, re.I)) for k, p in CUES]
HEDGE = re.compile(r"\b(could|might|maybe|perhaps|probably|would you|do you want|should we|what if|one option|if you)\b", re.I)

# The person settles things in more ways than an assistant does. These count only in the person's own messages.
_LEAD = r"^(?:(?:then|and|so|ok|okay|yes|no|please|also|actually|wait|fine|right)[,.!]?\s+)*"
OWN = [
    ("rejected", _LEAD + r"(?:skip|drop|scrap|ditch|forget|remove|don't|do not|never)\s+(?!worry|mind|know|understand|get\b)\w+"),
    ("rejected", r"\b(?:(?:not|never) going to|(?:we|i|they|there) (?:won't|will not)|(?:we|i) (?:don't|do not) (?!have|know|see|get|understand|think|care|remember)|dropping|(?:is|are) out\b)"),
    ("decision", r"\bswitch(?:ing)? to\b|^back to\b|\b(?:go|going) back to\b|\binstead\b|\b(?:it is|, then)[.!]?$|\bis (?:fixed|final|settled)\b"),
    ("decision", r"\blet's (?!see|say|talk|think|look|discuss|start|write|wait|check|try)\w+"),
    ("decision", r"(?:'ll| will) (?!ask|check|think|see|talk|let you|get back|look|try|be back|send you|read|tell|probably|do that later)\w+"),
    ("decision", r"\b(?:i'm|we're|i am|we are) (?:\w+ )?(?:cutting|switching|using|moving|skipping|keeping|removing|replacing|ordering|sticking|leaving out)\b"),
]
# Wording that settles a plan in a conversation, but is everyday talk in a coding session.
CHAT = [
    ("rejected", _LEAD + r"no (?!problem|idea|worries|thanks|thank|need|one\b|i\b|it\b|we\b|that\b|this\b|the\b)[\w ]+"),
    ("constraint", r"^(?:every(?:one|body)?|any(?:one|body)|nobody|no one|whoever)\b|\bonly\b(?! (?:sure|thing|problem|issue|if|because|question))|\bno exceptions\b"),
    ("decision", _LEAD + r"(?:use|keep|put|make|move|give|leave|set|cut|invite|limit|call|name|pick|choose|take|add)\s+(?!up\b|sure|sense)\w+"),
    ("decision", r"\b(?:stays?|waits? until|gets? (?:its|their) own)\b|, not \w+|\bmake it \w+|^(?:\w+ ){1,3}then[.!]?$"),
    ("fact", r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|sixty|ninety|hundred)\b"),
]
OWN, CHAT = ([(k, re.compile(p, re.I)) for k, p in x] for x in (OWN, CHAT))
UNFINISHED = re.compile(r"\b(?:the|an?|to|of|and|or|with|into|for|at|about|in|on|is|are|will|which|that|because|we'll (?:keep|use|make|put|add|book))$", re.I)
STOPPED = re.compile(r"\s*\[Request interrupted by user", re.I)

# How the person's next message answers a proposal.
YES = re.compile(r"(?:(?:haha|mm+|oh|ah|then|well|and)\W+)*(?:yes|yep|yeah|yup|agreed|exactly|perfect|absolutely|definitely|works|deal|approved|done|love (?:it|that)|good idea"
                 r"|sounds (?:good|great|right)|do (?:it|that)|go ahead|let's do (?:it|that)|👍|✅|👌)(?!\w)", re.I)
WEAK = re.compile(r"(?:ok|okay|right|sure|fine|good|great|nice|cool|alright|all right)\b\W*", re.I)
DOUBT = re.compile(r"\b(?:but|if|unless|maybe|perhaps|guess|think|not|unsure|depends|except|though|however|let me|first|later|hmm+|wait|no)\b|\?", re.I)
PERMISSION = re.compile(r"\b(?:want me to|shall i|should i|may i|can i|do i)\b", re.I)
OFFER = re.compile(r"^(?:should (?:we|the|it|they)|shall we|do you want|how about|would you like)\b|\bthen\?$", re.I)
SUGGEST = re.compile(r"^(?:then|so)\b|\b(?:would|could|should|suggest|recommend|i'd)\b", re.I)


def agreement(reply):
    """The words that clearly accept a proposal, or "". "Okay. What about X?" may only mean that it was read, so it does not count."""
    text = reply.strip()
    first, *rest = _sentences(text) or [""]
    if YES.match(first):
        return "" if DOUBT.search(first) else first
    weak = WEAK.match(first)
    if not weak or DOUBT.search(text):
        return ""
    after = " ".join([first[weak.end():], *rest]).strip()
    if not after or YES.match(after) or re.fullmatch(r"(?:thanks|thank you|please)\W*", after, re.I) or (not rest and _own_kind(first, True)):
        return first
    return ""


def _sentences(line):
    return [s.strip() for s in re.split(r"(?<!e\.g\.)(?<!i\.e\.)(?<=[.!?])\s+", line) if s.strip()]


def _own_kind(s, chat):
    return next((k for k, p in (*CUES[:4], *OWN, *(CHAT if chat else ())) if k != "fact" and p.search(s)), None)


def _lines(text):
    """(heading, sentence) for every sentence outside code blocks."""
    heading, text = None, re.sub(r"```.*?(```|\Z)", "", text, flags=re.S)
    for line in text.split("\n"):
        h = re.match(r"\s*#{1,6}\s+(.+)", line)
        if h:
            heading = h.group(1).strip(" #*:")[:60]
            continue
        for s in _sentences(re.sub(r"^\s*(?:[-*+>]|\d+[.)])\s+", "", line)):
            yield heading, s


def read_rules(messages, agent=False):
    """messages: [{id, role, text}] -> [memory]

    agent: a coding session. Its replies are mostly status reports full of numbers, so only their
    decisions, rejections and open questions count. What the person wrote always counts.
    A memory can carry `agreed`, the message and words that accepted it, or `implied`: an answer that is not worded as a decision.
    """
    out, last_topic = [], "General"
    cut = {m["id"] for m, later in zip(messages, messages[1:]) if STOPPED.match(later["text"])}
    messages = [m for m in messages if not STOPPED.match(m["text"])]
    for n, m in enumerate(messages):
        lines, person = list(_lines(m["text"])), m["role"] == "user"
        after = messages[n + 1] if n + 1 < len(messages) else None
        yes = agreement(after["text"]) if m["role"] == "assistant" and after and after["role"] == "user" else ""
        asked = lines[-1][1].endswith("?") if lines else False
        before = next(iter(list(_lines(messages[n - 1]["text"]))[-1:]), (None, ""))[1] if n and person and messages[n - 1]["role"] == "assistant" else ""
        answers = (before.endswith("?") or " or " in before) and not PERMISSION.search(before)
        found = []
        for i, (heading, s) in enumerate(lines):
            words, implied, last = len(s.split()), False, i == len(lines) - 1
            if person and words < 5 and agreement(s):
                continue  # it only accepts what the assistant said, and is kept as evidence there
            if len(s) > 400 or (last and UNFINISHED.search(s)) or (last and s[-1].isalnum() and m["id"] in cut):
                continue
            kind = _own_kind(s, not agent) if person else None
            kind = kind or next((k for k, p in (*CUES, *(CHAT[-1:] if person and not agent else ())) if p.search(s)), None)
            if person and kind and kind not in ("question", "fact") and HEDGE.search(s) and not s.endswith("?"):
                kind = "question"  # the person leans towards it, which is not a decision
            elif person and answers and i < 2 and (not kind or kind == "fact" and words < 4) and words < 25 and not s.endswith("?") and not DOUBT.search(s) and not agreement(s):
                kind, implied = "decision", True
            elif kind != "question" and (s.endswith("?") or HEDGE.search(s)):
                kind = None
            if not kind or (agent and m["role"] == "assistant" and kind in ("fact", "constraint")) or (words < 4 and not (person and (words > 1 or implied))):
                continue
            found.append({"heading": heading, "kind": kind, "quote": s, "implied": implied})
        if yes:
            # "Yes" to a question answers that question. Otherwise it accepts what the message proposed, unless that was a long list.
            sure = [x for x in found if x["kind"] in ("decision", "constraint", "rejected")]
            if asked:
                h, s = lines[-1]
                sure = [] if PERMISSION.search(s) or " or " in s or not OFFER.search(s) else [{"heading": h, "kind": "decision", "quote": s, "implied": False}]
                found += sure
            elif not sure and len(lines) <= 4:
                sure = [{"heading": h, "kind": "decision", "quote": s, "implied": False} for h, s in lines if SUGGEST.search(s) and not PERMISSION.search(s)][:1]
                found = [x for x in found if all(x["quote"] != y["quote"] for y in sure)] + sure
            for x in sure if len(sure) <= 3 else ():
                x["agreed"] = {"message_id": after["id"], "quote": yes}
        for x in found:
            s, heading = x["quote"], x["heading"]
            words = set(re.findall(r"[a-z]+", s.lower()))
            words |= {w[:-1] for w in words if w.endswith("s")}
            best = max(TOPICS, key=lambda t: len(TOPICS[t] & words))
            topic = heading or (best if TOPICS[best] & words else last_topic)
            last_topic = topic
            out.append({"topic": topic, "kind": x["kind"], "text": (f"{before} {s}" if x["implied"] and len(s.split()) < 4 else s).replace("**", ""), "message_id": m["id"], "quote": s, "about": "", "value": "",
                        "agreed": x.get("agreed"), "implied": x["implied"]})
    return out
