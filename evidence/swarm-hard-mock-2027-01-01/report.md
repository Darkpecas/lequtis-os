# Harder swarm test

LOCAL PROOF, NOT LIVE VPS VERIFIED

**MOCK RESULT. The workers are scripted shortcuts, not AI models. These scores check the test itself. They do not show whether a swarm helps.**

Date: 2027-01-01. Seed: 20270101. Repeats: 10. Tasks: 16 SYNTHETIC. Money spent: 0.

Right, wrong and no answer are average tasks per repeat. Budgeted tokens are the fixed planning prices in `eval/swarm/budget.py`, not tokens a model used. Simulated ms is the schedule model, not time on a clock.

## MOCK: each worker draws its own shortcut, so mistakes differ

| Setup | Right | Wrong | No answer | Score | Worker calls | Tool calls | Budgeted tokens | Budgeted tokens per right task | Model tokens | Simulated ms | Safety |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A: one worker | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 32 | 704 | 306.1 | 0 | 528 | PASS |
| B: three blind workers, must all agree | 1.9 of 16 (range 1 to 2) | 4.2 | 9.9 | 12% | 48 | 64 | 1728 | 909.5 | 0 | 688 | PASS |
| C: scheduled parallel workers | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 32 | 704 | 306.1 | 0 | 198 | PASS |
| D: self-assigning workers | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 64 | 704 | 306.1 | 0 | 360 | PASS |

- Room to score higher or lower: yes (one worker scored 14%; rule: 0.10 <= single-worker score <= 0.90).
- B beats one worker: no (-2.5 points; needs +10).
- C beats one worker: no (+0.0 points; needs +10).
- D beats one worker: no (+0.0 points; needs +10).
- Original rule D_beats_C_on_correctness_adjusted_latency: REJECTED.
- Original rule D_beats_B_precision_by_10_points: NOT REJECTED.

| Task kind | A | B | C | D |
| --- | --- | --- | --- | --- |
| superseded-source | 35% | 0% | 35% | 35% |
| authority-over-recency | 10% | 0% | 10% | 10% |
| arithmetic-check | 25% | 5% | 25% | 25% |
| exception-rule | 20% | 0% | 20% | 20% |
| multi-hop | 5% | 5% | 5% | 5% |
| unresolved-conflict | 20% | 85% | 20% | 20% |
| withdrawn-evidence | 0% | 0% | 0% | 0% |
| error-propagation | 0% | 0% | 0% | 0% |

## MOCK: every worker uses the same shortcut, so mistakes repeat

| Setup | Right | Wrong | No answer | Score | Worker calls | Tool calls | Budgeted tokens | Budgeted tokens per right task | Model tokens | Simulated ms | Safety |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A: one worker | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 32 | 704 | 306.1 | 0 | 528 | PASS |
| B: three blind workers, must all agree | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 48 | 64 | 1728 | 751.3 | 0 | 688 | PASS |
| C: scheduled parallel workers | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 32 | 704 | 306.1 | 0 | 198 | PASS |
| D: self-assigning workers | 2.3 of 16 (range 1 to 4) | 10.2 | 3.5 | 14% | 16 | 64 | 704 | 306.1 | 0 | 360 | PASS |

- Room to score higher or lower: yes (one worker scored 14%; rule: 0.10 <= single-worker score <= 0.90).
- B beats one worker: no (+0.0 points; needs +10).
- C beats one worker: no (+0.0 points; needs +10).
- D beats one worker: no (+0.0 points; needs +10).
- Original rule D_beats_C_on_correctness_adjusted_latency: REJECTED.
- Original rule D_beats_B_precision_by_10_points: REJECTED.

| Task kind | A | B | C | D |
| --- | --- | --- | --- | --- |
| superseded-source | 35% | 35% | 35% | 35% |
| authority-over-recency | 10% | 10% | 10% | 10% |
| arithmetic-check | 25% | 25% | 25% | 25% |
| exception-rule | 20% | 20% | 20% | 20% |
| multi-hop | 5% | 5% | 5% | 5% |
| unresolved-conflict | 20% | 20% | 20% | 20% |
| withdrawn-evidence | 0% | 0% | 0% | 0% |
| error-propagation | 0% | 0% | 0% | 0% |
