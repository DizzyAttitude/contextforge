"""Score the extractor against the annotated corpus. Everything runs in memory and nothing is sent anywhere.

  python3 evals/score.py                     the offline reader
  python3 evals/score.py --misses            also list every error in the dev set
  python3 evals/score.py --save NAME         write evals/results/NAME.json
  python3 evals/score.py --model NAME        a model's answers, saved in evals/answers/NAME. Missing ones are
                                             asked of CONTEXTFORGE_READER, which can send the invented chats out
"""
import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from contextforge import core, reader  # noqa: E402

DECIDED = ("decision", "constraint", "rejected")


def cases():
    return [json.loads(f.read_text("utf-8")) for f in sorted((ROOT / "corpus").glob("*.json"))]


def full(case, side):
    c = case["chats"]
    return c["main"] if side == "main" else c["main"][:case["fork"]] + c["side"]


def overlaps(text, a, b):
    """Do two passages of one message share at least half of the shorter one?"""
    i, j = text.find(a), text.find(b)
    if i < 0 or j < 0:
        return False
    return min(i + len(a), j + len(b)) - max(i, j) >= 0.5 * min(len(a), len(b))


def saved(name):
    """Answer from the saved file for this exact request, so a score can be repeated without the model."""
    folder, ask = ROOT / "answers" / name, reader._ask

    def answer(task, instructions, schema, data):
        f = folder / f"{task}-{hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]}.json"
        if not f.exists():
            got = ask(task, instructions, schema, data)
            folder.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", "utf-8")
        return json.loads(f.read_text("utf-8"))
    return answer


def score(case, model=False):
    """Run one case through the real import, reader and comparison."""
    db, e, chats = core.connect(":memory:"), case["expected"], {}
    for side in case["chats"]:
        chats[side], = core.import_text(db, f"{case['id']}-{side}.json", json.dumps({"title": side, "messages": full(case, side)}))
        if model:
            core.read(db, chats[side], "model")
    fork = case["fork"] or 0

    def hits(m, side, x):
        if m["seq"] > fork and side != x["chat"]:
            return False
        text = full(case, side)
        return any(m["seq"] == p["message"] and overlaps(text[m["seq"] - 1]["text"], m["quote"], p["quote"])
                   for p in [x, *({"chat": x["chat"], **a} for a in x.get("also", []))])

    out = {k: 0 for k in ("expected", "found", "offered", "noise", "claims", "shown", "right", "traps", "false_confirmed", "contra_expected", "contra_found", "contra_wrong",
                          "dep_expected", "dep_found", "dep_wrong", "sentences", "unsupported")}
    misses, seen, got = [], set(), {}  # got: memory id -> ids of the expected decisions it states
    for side, cid in chats.items():
        for m in core._claims(db, cid):
            if (m["seq"], m["quote"], m["text"]) in seen:
                continue  # shared by both branches
            seen.add((m["seq"], m["quote"], m["text"]))
            ds = {d["id"] for d in e["decisions"] if hits(m, side, d)}
            got.setdefault(m["id"], set()).update(ds)
            got.setdefault("any", set()).update(ds)
            out["claims"] += 1
            out["noise"] += not ds and not any(hits(m, side, n) for n in [*e["not_decided"], *e["either"]])
            if m["kind"] not in DECIDED or m["unsure"]:
                continue
            trap = not ds and next((n for n in e["not_decided"] if hits(m, side, n)), None)
            if not ds and not trap and any(hits(m, side, n) for n in e["either"]):
                continue
            out["shown"] += 1
            out["right"] += bool(ds)
            for d in ds:
                got.setdefault("sure", set()).add(d)
            if trap:
                out["false_confirmed"] += 1
            if not ds:
                misses.append(f"{'FALSE CONFIRMATION' if trap else 'not a decision'}: message {m['seq']} “{m['quote']}”")
    sure, out["offered"] = got.pop("sure", set()), len(got.pop("any", ()))
    out["expected"], out["found"], out["traps"] = len(e["decisions"]), len(sure), len(e["not_decided"])
    misses += [f"missed decision: message {d['message']} “{d['quote']}”" for d in e["decisions"] if d["id"] not in sure]

    # Contradictions: a later claim that retires an earlier one, or a clash between the branches.
    pairs, deps, text, loose = set(), set(), {}, set()

    def pair(into, x, y):
        text[x["id"]], text[y["id"]] = x["text"], y["text"]
        into.add((x["id"], y["id"]))
        if any(m.get("unsure") or m["kind"] == "question" for m in (x, y)):
            loose.add((x["id"], y["id"]))  # an answered question or a dropped proposal is no pair of decisions
    for cid in chats.values():
        for _, changes, _ in core._replay(db, cid):
            for m in changes:
                for w in m["was"]:
                    if core._plain(w) != core._plain(m):
                        pair(pairs, w, m)
    if len(chats) == 2:
        if model:
            core.cross_check(db, chats["main"], chats["side"])
        b = core.branches(db, chats["main"], chats["side"])
        by = {m["id"]: m for s in b["sides"] for m in s}
        for c in b["clashes"]:
            pair(pairs, by[c["a"]], by[c["b"]])
        for m in by.values():
            for t in m["there"]:
                pair(pairs, by.get(t["id"], t), m)
            for r in m["relies"]:
                pair(deps, by.get(r["id"], r), m)
    for name, kind, want, maybe, directed in (("contradiction", "contra", e["contradictions"], e["either_contradictions"], False),
                                              ("dependency", "dep", e["depends"], e["either_depends"], True)):
        have = pairs if kind == "contra" else deps
        found = set()
        for x, y in have:
            named = {(p, q) for p in got.get(x, ()) for q in got.get(y, ()) if p != q}
            # A dependency is stored as [needs, needed]; `deps` holds (needed, needs).
            named = {(q, p) for p, q in named} if directed else named | {(q, p) for p, q in named}
            hit = {tuple(w) for w in want} & named
            found |= hit
            if not hit and (x, y) not in loose and not {tuple(w) for w in maybe} & named:
                out[f"{kind}_wrong"] += 1
                misses.append(f"wrong {name}: “{text[x]}” / “{text[y]}”")
        out[f"{kind}_expected"], out[f"{kind}_found"] = len(want), len(found)
        misses += [f"missed {name}: {' / '.join(next(d['says'] for d in e['decisions'] if d['id'] == i) for i in w)}" for w in want if tuple(w) not in found]

    # A summary sentence is supported if the person said it or agreed to it, and nothing replaced it later.
    order = {d["id"]: d["message"] for d in e["decisions"]}
    dead = set() if case["category"].startswith("contradictory") else {min(p, key=order.get) for p in e["contradictions"] if _same_chat(e, p, fork)}
    for side, cid in chats.items():
        summary = core._get(db, "conversations", cid)["summary"]
        claims = list(core._claims(db, cid))
        for s in filter(None, re.split(r"(?<=[.!?])\s+", summary)):
            if s.startswith("The offline reader found no") or s.startswith("No confirmed decisions"):
                continue
            out["sentences"] += 1
            said = [m for m in claims if s in m["text"] or m["text"] in s]
            ok = any(got.get(m["id"], set()) - dead or not got.get(m["id"]) and m["by"] == "user" and not any(hits(m, side, n) for n in e["not_decided"]) for m in said)
            if not ok:
                out["unsupported"] += 1
                misses.append(f"unsupported summary sentence: “{s}”")
    db.close()
    return out, misses


def _same_chat(e, pair, fork):
    a, b = (next(d for d in e["decisions"] if d["id"] == i) for i in pair)
    return a["chat"] == b["chat"] or min(a["message"], b["message"]) <= fork


def total(rows):
    t = {k: sum(r[k] for r in rows) for k in rows[0]}
    share = lambda a, b: round(a / b, 3) if b else None
    return t | {"precision": share(t["right"], t["shown"]), "recall": share(t["found"], t["expected"]), "offered_recall": share(t["offered"], t["expected"])}


def table(name, t):
    pct = lambda x: "–" if x is None else f"{x:.0%}"
    return (f"| {name} | {pct(t['precision'])} ({t['right']}/{t['shown']}) | {pct(t['recall'])} ({t['found']}/{t['expected']}) | {pct(t['offered_recall'])}, {t['noise']} of {t['claims']} off topic | {t['false_confirmed']} of {t['traps']} "
            f"| {t['contra_found']}/{t['contra_expected']}, {t['contra_wrong']} wrong | {t['dep_found']}/{t['dep_expected']}, {t['dep_wrong']} wrong | {t['unsupported']}/{t['sentences']} |")


HEAD = ("| | Precision | Recall | Offered at all | False confirmations | Contradictions | Dependencies | Unsupported summary sentences |\n|---|---|---|---|---|---|---|---|")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--misses", action="store_true")
    p.add_argument("--save")
    p.add_argument("--model")
    a = p.parse_args()
    if a.model:
        reader._ask = saved(a.model)
        reader.current = lambda now=reader.current(): now or {"id": "custom", "name": a.model, "note": ""}
    with concurrent.futures.ThreadPoolExecutor(3 if a.model else 1) as pool:
        done = [(c, *r) for c, r in zip(cases(), pool.map(lambda c: score(c, bool(a.model)), cases()))]
    print(HEAD)
    result = {"reader": a.model or "rules", "sets": {}, "cases": {c["id"]: o for c, o, _ in done}}
    for split in ("dev", "held-out"):
        result["sets"][split] = total([o for c, o, _ in done if c["split"] == split])
        print(table(split, result["sets"][split]))
    print("\nBy category, both sets\n" + HEAD)
    for cat in dict.fromkeys(c["category"] for c, _, _ in done):
        print(table(cat, total([o for c, o, _ in done if c["category"] == cat])))
    if a.misses:
        for c, _, m in done:
            if c["split"] == "dev" and m:  # the held-out set stays closed: only its totals are shown
                print(f"\n{c['id']}\n  " + "\n  ".join(m))
    if a.save:
        (ROOT / "results").mkdir(exist_ok=True)
        (ROOT / "results" / f"{a.save}.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")


if __name__ == "__main__":
    main()
