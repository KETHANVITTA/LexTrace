# Evaluation report

embedding backend: `hashing`, reranker: `none`, top_k=5, current MIN_RELEVANCE=0.35

dataset: 23 answerable and 10 unanswerable questions over 2 short synthetic contracts (small, authored by the repo, so treat as a regression check, not a benchmark)


## Retrieval (does a retrieved chunk contain the answer?)

| metric | value |
|---|---|
| hit@1 | 20/23 = 87% |
| hit@3 | 22/23 = 96% |
| hit@5 | 22/23 = 96% |

Missed questions (best relevance in brackets): What is the cap on liability? [0.5]

## Relevance threshold sweep

Accepting a question means best relevance >= threshold. *Answerable accepted* should be high; *unanswerable refused* should be high.

| threshold | answerable accepted | unanswerable refused |
|---|---|---|
| 0.15 | 23/23 = 100% | 6/10 = 60% |
| 0.2 | 23/23 = 100% | 7/10 = 70% |
| 0.25 | 23/23 = 100% | 7/10 = 70% |
| 0.3 | 23/23 = 100% | 7/10 = 70% |
| 0.35 | 22/23 = 96% | 8/10 = 80% |  <- current
| 0.4 | 21/23 = 91% | 8/10 = 80% |
| 0.5 | 21/23 = 91% | 8/10 = 80% |
| 0.6 | 14/23 = 61% | 8/10 = 80% |

## Answer validation (does it flag unsupported answers?)

flagged correctly: 10, missed: 3, good answers wrongly flagged: 0, good answers passed: 9
- recall on bad answers: 10/13 = 77%
- false-alarm rate on good answers: 0/9 = 0%

| case type | correct | total |
|---|---|---|
| grounded | 8 | 8 |
| refusal | 1 | 1 |
| wrong number (words) | 2 | 2 |
| wrong number (digits) | 1 | 1 |
| invented figure | 1 | 1 |
| fabricated quote | 2 | 2 |
| invalid citation | 1 | 1 |
| invented fact | 2 | 2 |
| unsupported claim | 1 | 1 |
| meaning flip (known miss) | 0 | 3 |
