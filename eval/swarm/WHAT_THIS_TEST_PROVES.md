# What the swarm test can and cannot prove

LOCAL PROOF, NOT LIVE VPS VERIFIED. Plain-language note, 2027-01-01.

## What was wrong with the first test

On 10 November 2026 four setups did eight easy made-up tasks. It was run twice:
once with mock workers and once with a real, small, free model. Every setup
scored 100% both times, so nobody could come out ahead. Three blind workers cost
about 2.5 times as many budgeted tokens as one worker (864 against 352). The
scheduled and self-assigning setups cost the same tokens as one worker. The
self-assigning setup made twice as many tool calls.

## What changed

There are now sixteen harder tasks. Each has one right answer and at least one
tempting wrong one: an out-of-date notice, a rumour repeated three times, a sum
to check, an exception to a rule, a withdrawn record, or an early mistake that
spoils later tasks. The old tasks and results are still there.

## The new result is a mock

| Setup | Mock score, mistakes differ | Mock score, mistakes repeat | Worker calls | Budgeted tokens |
| --- | --- | --- | --- | --- |
| One worker | 14% | 14% | 16 | 704 |
| Three blind workers | 12% | 14% | 48 | 1,728 |
| Scheduled parallel | 14% | 14% | 16 | 704 |
| Self-assigning | 14% | 14% | 16 | 704 |

The mock workers are simple scripted shortcuts, such as "believe the newest
note". They are not AI. Full figures:
`evidence/swarm-hard-mock-2027-01-01/report.md`. Money spent: 0.

## What this can prove

- One worker no longer gets full marks automatically, so there is room for
  another setup to do better.
- Right, wrong and "I don't know" answers are marked separately, and every
  setup is charged by the same price list.
- Three blind workers can hold back a mistake when they disagree. In the mock
  they gave 4.2 wrong answers instead of 10.2, but said "I don't know" more
  often, so their score did not rise.
- If all workers make the same mistake, asking three gives the same score for
  about 2.5 times the tokens.

## What this cannot prove

- That a swarm is better or worse than one AI worker. No AI was used. The mock
  scores follow from the shortcuts and tasks we wrote.
- That three workers could outvote one bad answer. In this setup all three must
  agree, otherwise the answer is "I don't know".
- That scheduled or self-assigning workers are smarter. In the mock they ask the
  same worker once per task, so their scores match one worker by design. Only
  their simulated time and tool calls differ.
- Anything about D against B from the "mistakes differ" table. The old precision
  rule there says "not rejected", but that comes from the scripted shortcuts.
- Real cost or real speed. Tokens are fixed planning prices and time is simulated.

## The next real check, still free

Run the same tasks with the small free model used in November:

    python3 -m eval.swarm.hard_run --provider local --out evidence/swarm-hard-local-<date>

It needs the pinned model file from huggingface.co and the pinned `llama-cli`.
This was not run on 2027-01-01 because that site was blocked where the work was
done. If one worker scores below 10% or above 90%, the tasks are too hard or too
easy for that model and the comparison should not be used.
