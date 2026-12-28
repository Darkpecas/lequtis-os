# LeQutis v5 — design and acceptance tests for the builder

Author: Q (technical designer). Builder: Kimi K3. Status: v5.4.2 is on local `master`; branch
`lequtis-v5-skeleton` is at v5.4.1 (draft PR #84). Nothing here is a GO to merge into `main`; Alan decides that.

## 1. The idea

Build her like a human: skeleton first, then one system at a time, each with a test that would
fail without it.

```
                     ┌──────────────────────────── one process: run_once ───────────────────────────┐
  GOAL (agenda)  →   TASK (criterion fixed)  →   EXECUTION (correlation id, artifact, challenge)  →   STATE (memory)   →   AUDIT (events)
                     └──────────────────────────────────────────────────────────────────────────────┘
                                                        │
                                      separate process: verifier_main.py
                                      reads: task payload + sealed hash + artifact + staged memory
                                      writes: verifier_observations row
```

Rules the skeleton already enforces (do not regress them):

1. **One spine.** Work happens only through `run_once`. No second engine, no side door.
2. **Criterion before action.** The acceptance criterion is written into the task payload and its
   SHA-256 is sealed in the execution row and a chained `criterion.sealed` event at claim time.
3. **Nothing counts until verified.** Actions write to `memory_staging`. Only an `accepted`
   verdict from the separate verifier promotes it, in the same transaction as `succeeded`.
4. **The verifier is not the worker.** Separate process; reads the artifact and staging row, not
   the worker's self-report; its stdout is cross-checked against its own observation row.
5. **State and audit commit together.** Every state change and its events share one SQLite
   transaction. The anchor file is written after commit; a lagging anchor is `anchor_behind`,
   not tampering, and `reanchor` heals it only from a valid prefix and only with a recorded
   operator decision.
6. **Fail closed, park the bad goal.** An unsupported goal is `parked`, never retried at the head.
7. **Dead runs are closed.** `recover()` marks executions whose worker pid is gone as
   `failed('crashed')`, discards staging, and returns the goal to `open`.
8. **Every failed attempt counts.** A goal that fails `MAX_ATTEMPTS` (3) times in any way
   (crashed, rejected, unsupported, error) is parked, not retried. A rejection returns the goal
   to `open` only while it is under the cap. (v5.4.2)

## 2. Systems roadmap (skeleton → systems)

| # | System | What it adds | Status |
|---|---|---|---|
| 0 | Skeleton | spine, tables, CLI | done (v5.0–5.2) |
| 1 | Verification | sealed criterion, staging, observation cross-check | done |
| 2 | Recovery | single-transaction events, anchor lag, operator-gated reanchor, dead-run recovery, pid-reuse check, attempt cap | done (v5.4.2) |
| 3 | Senses / actions | two or three local actions, each with its own accept type | next — Kimi K3 building |
| 4 | Approval gate | Amber/Red classification and a decision made outside the acting process, before any external act | not built; moved ahead of memory |
| 5 | Gate trust | fail-closed PR gate; reviewer-author check; gate cannot be declared done while the decision sits in the acting process | not built |
| 6 | Memory | episodic vs semantic kinds, supersede/forget with events | not built |
| 7 | Review | nightly review over `events` | not built |
| 8 | Backup / off-host anchor | isolated restore test; anchor outside the worker's reach; outbox for external side effects | not built |

The gate (4) comes before memory (6): memory is a data model and can wait; the gate is a safety
boundary and every later action depends on it. It is also the system most likely to be tested
adversarially.

## 3. How to add system 3 (senses / actions) — acceptance tests

Scope cap for the first batch (agreed with The Oracle): **at most three local actions, each with
a deterministic criterion the verifier can compute itself** — for example, write a note to a named
file and read it back; add a memory with a structured kind. Anything whose correctness needs a
model to judge waits for an independent verifier design. No action that touches the outside
world in this batch.

Each new action is a small, separate function with three parts: `parse`, `act` (writes to
staging or produces an artifact), `accept` (a criterion type the verifier already understands or
gains with a test). A new action is done only when all of these hold:

- **A1 red test first.** A test that fails before the action exists (e.g. a goal using the new
  action fails `unsupported_action`), then passes after.
- **A2 criterion declared.** The task payload contains `accept` with a type the verifier
  implements; an action with no criterion is a bug, not a feature.
- **A3 rejection leaves nothing, and the cap applies.** With the verifier forced to reject, the
  action's state change is absent after the run (staging 0, target table unchanged) and the goal
  is back to `open` while under the cap. After `MAX_ATTEMPTS` rejected attempts the goal is
  `parked` and `run_once` returns idle — A3 as written does not license a hot loop.
- **A4 sealed criterion.** Rewriting the task payload and artifact to match bad work is rejected
  with `criterion_event_mismatch` or `criterion_seal_mismatch`.
- **A5 no external side effect without the gate.** Any action that would touch the outside world
  (send, buy, call, post, delete) cannot be added until system 4 exists; until then it must be
  refused by `parse` with `unsupported_action` and a test proving that. And system 4 itself
  cannot be declared done while the approval decision is taken by the same process and the same
  principal as the action: the gate's acceptance test is that an Amber or Red goal cannot run
  even when `run_once` is invoked directly, with no approval record from a different principal.
- **A6 full suite green** (23 existing tests plus the new ones) from a fresh clone.

## 4. Known gaps (do not paper over)

- The anchor lives beside the database; a principal who can write the whole state directory can
  rewrite everything and still verify ok. See THREAT_MODEL.md.
- A goal whose verification keeps failing was uncapped until v5.4.2; the attempt cap now counts
  crashes, rejections, unsupported actions and errors alike. Do not regress it to a crash-only count.
- The operator flag for `reanchor` is only as trustworthy as who can run the CLI: anyone who can
  run it as the operator can reanchor, or kill a worker three times to park a goal. That is the
  boundary of the threat model, recorded in THREAT_MODEL.md, not a defect to fix in the cap.
- No outbox yet for side effects outside the database (there are none yet, so nothing to lose).
- No backup/restore or isolated restore test.
- No approval gate, no nightly review.

Evidence label on everything until it runs on the real host: `LOCAL PROOF, NOT LIVE VPS VERIFIED`.
