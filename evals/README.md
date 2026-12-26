# Evaluation corpus

32 short, invented conversations with the expected result for each, to measure how well ContextForge finds decisions. No real chat was used or paraphrased.

The conversations and expected results were written and committed before the extractor ran on any of them. `git log -- evals` shows the order.

| Set | Cases | Use |
|---|---|---|
| `dev` | 18 | Looked at while improving the extractor |
| `held-out` | 14 | Scored, but not used to choose or tune a rule |

**What this cannot show.** One author wrote the conversations, the labels and the rules. All chats are short, in English and tidier than real ones. The held-out set guards against tuning to single examples, not against the author's own idea of how people talk. Treat the numbers as a way to compare versions, not as accuracy on your chats.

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
| False confirmations | Passages labelled *not decided* that are shown as decided. The most harmful error |
| Contradictions | Pairs found, missed and wrongly reported |
| Dependencies | Pairs found, missed and wrongly reported |
| Unsupported summary sentences | Sentences in a summary that do not state a decision that still stands |

Facts are left out of precision and recall, because ContextForge offers them separately.
