# Evaluation corpus

32 short, invented conversations with the expected result for each, to measure how well ContextForge finds decisions. No real chat was used or paraphrased.

The conversations and expected results were written and committed before the extractor ran on any of them. `git log -- evals` shows the order.

| Set | Cases | Use |
|---|---|---|
| `dev` | 18 | Looked at while improving the extractor |
| `held-out` | 14 | Scored, but not used to choose or tune a rule |

**What this cannot show.** One author wrote the conversations, the labels and the rules. All chats are short, in English and tidier than real ones. The held-out set guards against tuning to single examples, not against the author's own idea of how people talk. Treat the numbers as a way to compare versions, not as accuracy on your chats.

## Results

Held-out set, 14 chats with 60 expected decisions, 26 December 2026:

| | 0.1.0 rules | 0.2.0 before this work | 0.2.0 rules (default) | Codex through the reader interface (optional) |
|---|---|---|---|---|
| Decisions the person can see and pick | 20% | 20% | **83%** | 100% |
| Decisions shown as decided (recall) | 13% | 8% | **52%** | 97% |
| Shown as decided and right (precision) | 44% | 83% | **97%** | 82% |
| Unconfirmed proposals shown as decided | 9 of 18 | 1 of 18 | **0 of 18** | 1 of 18 |
| Contradictions found | 0 of 9 | 0 of 9 | **1 of 9** | 6 of 9, and 6 wrong ones |
| Dependencies found | not offered | 0 of 4 | **1 of 4** | 1 of 4, and 18 wrong ones |
| Unsupported summary sentences | 5 of 16 | 5 of 16 | **0 of 32** | 3 of 51 |

"Before this work" is commit `2a6f595`, where the marks for unconfirmed claims were new and the reading rules were still those of 0.1.0. The full numbers are in `results/`. For the dev set, run `python3 evals/score.py`.

What this says:

- **The rules are careful and incomplete.** What they show as decided is almost always right. About a third of the decisions come with a mark or as a fact, and 1 in 6 is missing.
- **Contradictions and dependencies in other words need a person or a model.** The rules find few of them. In the dev set, which the rules were tuned on, they find 5 of 8 contradictions, so do not expect that elsewhere.
- **A model finds nearly everything and claims too much.** It takes wishes and background remarks for decisions, and it links claims that merely follow each other. That is why the offline rules stay the default and every pick stays with the person.
- Codex is one model at one setting (its default model, low effort), run once. Haiku was not measured. Other models will differ.

Some misses are a matter of taste. In one dev chat the person answers "Yes, so only eighty seats" to "Then the audience has to sit close to the stage". The label does not count the second sentence as decided, the reader does, and the label was left as it was.

## Run it

```bash
python3 evals/score.py --misses
```

```bash
python3 evals/score.py --model codex
```

The second line scores the saved answers in `answers/codex`, so it needs no model. A new name asks the command in `CONTEXTFORGE_READER` and saves what it says ([setup](../docs/readers.md)). The answers were given by a model to invented chats.

The scorer was corrected twice after the first run, and never the labels. The offline results before and after are the same except for the summary count. It first counted true background sentences in a summary as unsupported, and it counted an answered question as a wrong contradiction, against the definition below.

## How the labels were set

- **Decision:** the person states a choice, a limit or a rejection as settled, or clearly agrees to a proposal. Each one that could be merged by itself is one entry. A reversed decision still counts, because it was decided at the time.
- **Not decided:** proposals nobody confirmed, conditions ("if the budget allows it"), leanings, open questions and sentences that were cut off.
- **Either:** people could fairly disagree. These count neither for nor against.
- **Contradiction:** two decisions that cannot both be followed. This covers reversals inside a chat and differences between branches.
- **Depends:** the second decision was only possible or necessary because of the first. The words differ on purpose.

`also` names other passages that prove the same decision, such as the reply that agreed to it.

## What is measured

A found claim matches an expected decision if it quotes the same message and the two passages overlap by at least half of the shorter one.

| Measure | Meaning |
|---|---|
| Precision | Of the claims shown as decided, the share that was decided |
| Recall | Of the expected decisions, the share that was found and shown as decided |
| Offered at all | The share of expected decisions that the person can see and pick, including those marked as unconfirmed or as a fact. "Off topic" counts offered claims that match no label |
| False confirmations | Passages labelled *not decided* that are shown as decided. The most harmful error |
| Contradictions, dependencies | Expected pairs that were found, and pairs of two claims shown as decided that were reported wrongly |
| Unsupported summary sentences | Sentences in a summary that the person neither said nor agreed to, or that were replaced later |

Facts are left out of precision and recall, because ContextForge offers them separately.
