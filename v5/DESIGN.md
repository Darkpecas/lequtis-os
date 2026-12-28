# LeQutis v5 — design and acceptance tests for the builder

Author: Q (technical designer). Builder: Kimi K3. Status: v5.5.2 (system 3 senses/actions plus a recorded no-op migration from 5.4 that verifies the chain against the existing anchor before it records anything) is on
branch `lequtis-v5-skeleton` (draft PR #84). Nothing here is a GO to merge into `main`; Alan decides that.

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
9. **Actions are registered.** Each action declares `parse`, `act`, `accept` and a risk level.
   Unknown or malformed goals park; they are never guessed. (v5.5)

## 2. Systems roadmap (skeleton → systems)

| # | System | What it adds | Status |
|---|---|---|---|
| 0 | Skeleton | spine, tables, CLI | done (v5.0–5.2) |
| 1 | Verification | sealed criterion, staging, observation cross-check | done |
| 2 | Recovery | single-transaction events, anchor lag, operator-gated reanchor, dead-run recovery, pid-reuse check, attempt cap | done (v5.4.2) |
| 3 | Senses / actions | action registry; `remember:`, `note <label>: <text>`, `recall: <text>`; external verbs refused before any act | done (v5.5, Kimi K3) |
| 4 | Approval gate | risk declared per action; Amber/Red needs a recorded approval from a different principal before any act | next — design below |
| 5 | Gate trust | fail-closed PR gate; reviewer-author check | not built |
| 6 | Memory | episodic vs semantic kinds, supersede/forget with events | not built |
| 7 | Review | nightly review over `events` | not built |
| 8 | Backup / off-host anchor / outbox | isolated restore test; anchor outside the worker's reach; outbox for external side effects | not built |

The gate (4) comes before memory (6): memory is a data model and can wait; the gate is a safety
boundary and every later action depends on it. It is also the system most likely to be tested
adversarially.

## 3. System 3 (senses / actions) — how it was built, and what stays true

Each new action is a small, separate function in the `ACTIONS` registry with three parts:
`parse`, `act` (writes to staging or produces an artifact), `accept` (a criterion type the
verifier computes itself). What system 3 delivered:

- `remember: <text>` — kind `semantic`, criterion `memory_equals` (unchanged).
- `note <label>: <text>` — kind `note:<label>`, criterion `note_equals` (kind, label, text sealed).
- `recall: <text>` — read-only sense over persisted memory, no staging row, `execution.observed`
  event, criterion `memory_present`; fails closed with `memory_absent`.
- External verbs (send, email, buy, order, pay, call, post, delete, publish, upload, transfer,
  book, subscribe, deploy, run, ...) are refused by `parse` before any act: goal `parked`, no
  staging, no artifact, `execution.failed` carries `refused: external_side_effect` and the verb.
  The list only ever refuses; external words inside a local action are only text.

Acceptance tests A1–A6 (all met in `tests/test_system3.py` plus the original suite, 39 tests):

- **A1 red test first.** `tests/test_system3.py` at f11599e failed 10 and errored 4 on v5.4.1;
  the implementation commit turned all 36 green.
- **A2 criterion declared.** Every action declares `accept` with a type in `verifier_main.ACCEPT_TYPES`;
  an action with no criterion is a bug.
- **A3 rejection leaves nothing, and the cap applies.** With the verifier forced to reject, staging
  is 0 and the target unchanged; the goal is back to `open` while under the cap and `parked` after
  `MAX_ATTEMPTS` rejected attempts; `run_once` then returns idle.
- **A4 sealed criterion.** Rewriting the task payload and artifact to match bad work is rejected
  with `criterion_seal_mismatch` / `criterion_event_mismatch`.
- **A5 no external side effect without the gate.** External verbs refused before any act. And
  system 4 itself cannot be declared done while the approval decision is taken by the same process
  and the same principal as the action: the test is that an Amber or Red goal cannot run even when
  `run_once` is invoked directly, with no approval record from a different principal.
- **A6 full suite green** from a fresh clone (39 tests at v5.5).

Scope cap for any further action: at most three local actions with deterministic criteria the
verifier computes itself; anything whose correctness needs a model to judge waits.

## 4. System 4 — approval gate (design and acceptance tests B1–B8)

### What this gate is, and is not

The gate is a **procedural control against accidents and haste, not a security boundary**, until
the approver runs as a different OS principal from the worker. A mode-0600 key file readable by
the same OS user as the worker is a speed bump, not a credential: the worker can read it, and if
the key path sits in the environment `run_once` inherits it. The strongest cheap version on one
host is a separate approvals store (its own SQLite file) owned by the operator user, written only
through an operator-owned socket; the worker can read it and cannot write it. That only holds if
the worker actually runs as a different user. On a single-user host nothing separates approver
from worker cryptographically, and THREAT_MODEL.md will say so in those words.

### Classification: declared at registration, fail closed

Risk is a property each action declares when it is registered, not a guess from the goal's
wording. Verb-prefix matching is out: a green action whose text happens to contain "send" or
"buy" would be misclassified, and a new action with an unexpected name would hide.

- Green: local, reversible, inside the state directory only (`note`, `recall`).
- Amber: messages, spend, bookings, commitments, profile changes, and **memory writes** —
  `remember:` is not external, but it is how private data ends up in the database, so it is Amber
  until a redaction rule exists.
- Red: legal, tax, health, identity, contracts, large spend, deletion.
- Unknown or unregistered action: `unsupported_action`, parked, as today.
- A test asserts every registered action declares a risk level; registration without one is a bug.

System 4 adds no external action. Until a later system adds real external actions, an Amber or Red
goal is recorded as `awaiting_approval` and never executed.

### Decision on `remember:` (recorded: option b)

`remember:` stays Green for now; it is local, reversible and in scope. Making it Amber on a
single-user host would block the one action the skeleton exists to demonstrate and break the
existing tests. The condition is recorded rather than implied: while `remember:` is Green, the
memory store is host-local only and nothing in it may be read by any action other than `recall`
until the gate exists. Reclassification to Amber is triggered by either a second OS principal
existing or a redaction rule being added. Q, Oracle and the Chief of Staff all recommend (b);
Alan's word overrules.

The alternative (a), making it Amber now and updating the tests to approve first, stays on the
record as the stricter option for when a second principal exists.

### Data

- `agenda` gains `risk TEXT NOT NULL`, `action TEXT NOT NULL`, `goal_sha256 TEXT NOT NULL`.
  `goal_sha256 = sha256(canonical({agenda_id, title, action, risk, accept}))`, fixed at creation.
  The title and action of a goal are immutable once created.
- Approvals live in a separate store (own SQLite file, operator-owned), table `approvals(id,
  agenda_id, goal_sha256, action, risk, approved_by, approver_principal, method, reason, created,
  expires, consumed_execution_id)`.
- `executions` gains `worker_principal TEXT` (the OS uid/user the kernel is running as, recorded
  at claim time from the OS, not passed on the command line).
- New events: `goal.awaiting_approval`, `approval.recorded`, `approval.consumed`,
  `approval.refused`.

### Kernel rules

1. `run_once` claims only `open` goals. For an Amber or Red goal with no valid approval it writes
   no task and no execution: it sets the goal to `awaiting_approval`, appends
   `goal.awaiting_approval` (with `goal_sha256`, `risk`), and moves on to the next open goal (no
   head-of-line blocking). Return status `awaiting_approval`.
2. An approval is valid only when all hold: `agenda_id` matches; `goal_sha256` equals the goal's
   sealed hash; not expired; not consumed; and `approver_principal` (recorded by the operator
   tool from the OS) differs from the worker's recorded principal. On claim the kernel sets
   `consumed_execution_id` in the same transaction as `goal.claimed` and appends
   `approval.consumed`. One approval, one goal, one execution — never a class approval, which
   would be a standing authorisation and contradicts the rule that each external act needs
   approval of the exact wording.
3. Expiry: Amber default 24 h; Red default 1 h, and the approver may set a shorter one, never
   longer than the default without a recorded reason.
4. Approval is written only by the operator tool (`lequtis.py approve <agenda_id> --reason
   <text>`), which talks to the operator-owned approvals store/socket. No function reachable from
   `run_once` writes to `approvals`.
5. Refusals: `approval_goal_mismatch`, `approval_expired`, `approval_already_consumed`,
   `approval_same_principal`. A refused approval is recorded as `approval.refused` and does not
   count toward the attempt cap; neither does an `awaiting_approval` goal.
6. `status` lists `awaiting_approval` goals plainly with risk, age and whether an approval is on
   file.

### Outbox (system 8, after the gate — not inside it)

System 4 records intent and approval only. When the outbox arrives it changes the failure model:
if approval is consumed at claim and the external send happens later, a crash in between leaves
an approval spent with no effect. Exactly-once is not available for an external send. Choose and
record one:

- at-most-once with a recorded gap (approval spent, nothing sent, visible in `events`), or
- at-least-once with a provider idempotency key, and the verifier checks the provider's receipt,
  never the outbox's own self-report.

### Acceptance tests B1–B8 (red first)

- B1 Amber refused before any action: an Amber goal goes `awaiting_approval`, no task or
  execution row for it, `run_once` returns `awaiting_approval`, and a green goal behind it
  still succeeds.
- B2 Direct invocation: calling `run_once()` directly on an Amber or Red goal with no approval
  does not execute it; the test fails if any execution for that goal reaches `running`.
- B3 No self-approval: an approval written by the worker's principal is refused with
  `approval_same_principal`; one written by a different recorded principal is accepted and
  writes one `approvals` row plus an `approval.recorded` event in one transaction. On a
  single-user host the positive branch is exercised only by injecting a distinct recorded
  principal in the test and is not reachable in production; a passing B3 must not be read as
  proof the gate works for real approvals on one user.
- B4 Binding: an approval for goal A does not run goal B; editing the goal title after approval
  gives `approval_goal_mismatch`; an expired approval gives `approval_expired`.
- B5 One-time: after a goal runs once under an approval, a second run needs a fresh approval
  (`approval_already_consumed`).
- B6 Worker cannot write the store: the worker process attempting to write an approval through
  the kernel's own interface is refused and no row appears. This is an interface refusal, not
  OS enforcement, until the users differ.
- B7 Registration: every registered action declares a risk level; an unregistered action is
  `unsupported_action`.
- B8 Audit and suite: events `goal.awaiting_approval`, `approval.recorded`, `approval.consumed`,
  `approval.refused` are chained and `verify` is ok; `awaiting_approval` goals do not consume the
  attempt cap; full suite green from a fresh clone.

## 5. Known gaps (do not paper over)

- The anchor lives beside the database; a principal who can write the whole state directory can
  rewrite everything and still verify ok. See THREAT_MODEL.md.
- A goal whose verification keeps failing was uncapped until v5.4.2; the attempt cap now counts
  crashes, rejections, unsupported actions and errors alike. Do not regress it to a crash-only count.
- The operator flag for `reanchor` is only as trustworthy as who can run the CLI: anyone who can
  run it as the operator can reanchor, or kill a worker three times to park a goal. That is the
  boundary of the threat model, recorded in THREAT_MODEL.md, not a defect to fix in the cap.
- A parked goal has no CLI to reopen it yet; reopening is an operator decision and belongs with
  system 4 or later.
- `recall:` treats "not found" as failure (`memory_absent`). If a valid "nothing there" answer is
  wanted, that is a separate criterion type.
- No outbox yet for side effects outside the database (there are none yet, so nothing to lose).
- No backup/restore or isolated restore test.
- No approval gate, no nightly review.

Evidence label on everything until it runs on the real host: `LOCAL PROOF, NOT LIVE VPS VERIFIED`.
