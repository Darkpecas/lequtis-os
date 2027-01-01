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
| 4 | Approval gate | risk declared per action; Amber/Red needs a recorded approval from a different principal before any act | in build — Kimi K3, on e22b94c (v5.5.2); design §4 |
| 5 | Gate trust | fail-closed PR gate; reviewer-author check | designed §5.1 |
| 6 | Memory | episodic vs semantic kinds, supersede/forget with events | designed §5.2 |
| 7 | Review | nightly review over `events` | designed §5.4 |
| 8 | Backup / off-host anchor / outbox | isolated restore test; anchor outside the worker's reach; outbox for external side effects | designed §5.3 (backup, signed anchor) and §5.5 (outbox) |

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
  at claim time from the OS, not passed on the command line) and `approval_id TEXT` (nullable; the
  approval this execution consumed, if any).
- New events: `goal.awaiting_approval`, `approval.recorded`, `approval.consumed`,
  `approval.refused`.

### Kernel rules

1. `run_once` claims only `open` goals. For an Amber or Red goal with no valid approval it writes
   no task and no execution: it sets the goal to `awaiting_approval`, appends
   `goal.awaiting_approval` (with `goal_sha256`, `risk`), and moves on to the next open goal (no
   head-of-line blocking). Return status `awaiting_approval`.
2. An approval is valid only when all hold: `agenda_id` matches; `goal_sha256` equals the goal's
   sealed hash; not expired; not consumed; and `approver_principal` (recorded by the operator
   tool from the OS) differs from the worker's recorded principal. Consumption is recorded in
   the main database, in the same transaction as `goal.claimed`: the `executions` row carries
   `approval_id`, and `approval.consumed` is appended. An approval is consumed when any
   `executions` row carries its id (whatever that execution's later status) or, for legacy
   rows, `approvals.consumed_execution_id` is set; the kernel never writes the approvals store.
   Ruling (Q, 28 Dec, on Kimi's open point): the earlier ATTACH + `UPDATE consumed_execution_id`
   path was rejected — the main DB is WAL and the attached store is rollback-journal, so a
   crash mid-commit is not guaranteed atomic across the two files, and the unsafe direction is a
   committed claim whose consumption was lost. One approval, one goal, one execution — never a
   class approval, which would be a standing authorisation and contradicts the rule that each
   external act needs approval of the exact wording.
3. Expiry: Amber default 24 h; Red default 1 h, and the approver may set a shorter one, never
   longer than the default without a recorded reason.
4. Approval is written only by the operator tool (`core/operator_tool.py approve <agenda_id>
   --reason <text>`), which owns the approvals store and creates it (0600) on first use. No
   function reachable from `run_once` writes to `approvals`: the kernel opens the store read-only
   and has no other handle on it.
5. Refusals: `approval_goal_mismatch`, `approval_expired`, `approval_already_consumed`,
   `approval_same_principal`. A refused approval is recorded as `approval.refused` and does not
   count toward the attempt cap; neither does an `awaiting_approval` goal.
6. Recorded approval required (Oracle, 28 Dec, item 6; keyed on `approval_id`, Oracle's
   correction of 16:53 UTC). An approval row in the store is not enough. A valid approval is
   identified by its `approval_id` (the store's `approvals.id`, which is also `approval_id` in
   every approval event): that `approval_id` must appear in a chained `approval.recorded` event
   with the same `agenda_id` and `goal_sha256`, and that `approval_id` must not already be
   consumed. Otherwise refuse with `approval_unrecorded` (or `approval_already_consumed` if it
   was consumed) and log `approval.refused`, exactly as for the other refusals. An approval that
   exists only in the store (hand-inserted, restored from a stale copy, or written by a tool that
   crashed before logging) never releases a goal, even when the same goal already has another,
   recorded approval on file.
7. Verify replay checks (Oracle, 28 Dec, item 7, keyed on `approval_id`): `verify` fails with
   `approval_replay` when one `approval_id` appears in more than one `approval.consumed` event,
   or in `approval.consumed` while an `executions.approval_id` already carries it; and with
   `approval_unrecorded` when an `approval.consumed` names an `approval_id` with no chained
   `approval.recorded` matching its `agenda_id` and `goal_sha256`. An approvals store edited after
   the fact therefore cannot make the log look consistent.
   Consumption is per approval, not per goal: one goal may legitimately carry two approvals and
   two `approval.consumed` events (first approval spent on an attempt that failed verification,
   goal back to `open`, fresh approval, retry succeeds), and `verify` must stay ok on that run.
8. `status` lists `awaiting_approval` goals plainly with risk, age and whether an approval is on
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

### v5.6 follow-up acceptance tests B9–B17 (frozen before the follow-up build)

These extend B1–B8 for the follow-up on 75521ed (consumption in the main database; recorded
approval; replay checks). Frozen by Q on 28 Dec 2026; the sha256 of this section and the test
file is recorded in the build note before implementation starts. Any later edit is a logged
FINDING, not a silent amendment. Each test names the rule it proves.

- B9 Read-only store still works (rule 2, §5.1). With a valid recorded approval on file,
  `chmod 0444` (or 0400) on `approvals.db` before `run_once`: the goal still claims and succeeds;
  the kernel never writes the store; `approvals.consumed_execution_id` stays NULL; the
  `executions` row carries `approval_id` equal to the approval's id; one `approval.consumed`
  event; `verify` ok.
- B10 Store reset cannot replay (rule 2, B5). After a real approved run, set
  `consumed_execution_id` back to NULL in the store and return the goal to `open`: the next
  `run_once` refuses with `approval_already_consumed`, writes no new execution row, and the log
  still has exactly one `approval.consumed` for that `approval_id`.
- B11 Column, not store (rule 2, B3 updated). A successful approved run records the consuming
  execution in `executions.approval_id` (B3's old assertion on `consumed_execution_id` is
  replaced, not kept alongside).
- B12 Ghost row refused (rule 6). A row inserted directly into `approvals.db` (valid-looking:
  different principal, unexpired, right `agenda_id` and `goal_sha256`) with no
  `approval.recorded` event in the chain is refused with `approval_unrecorded`; no execution
  row; `approval.refused` logged; goal stays `awaiting_approval`. Repeat with a second, recorded
  approval already on file for the same goal: the ghost must still not be the one consumed.
- B13 Verify rejects unrecorded consumption (rule 7). A log containing `approval.consumed` for an
  `approval_id` with no chained `approval.recorded` matching its `agenda_id` and `goal_sha256`
  makes `verify` fail with `approval_unrecorded`.
- B14 Verify rejects replay (rule 7). A log with two `approval.consumed` events for one
  `approval_id`, or an `approval.consumed` while an `executions.approval_id` already carries that
  id, makes `verify` fail with `approval_replay`.
- B15 Legitimate retry stays green (rule 7, not over-tightened). One Amber goal: first approval
  consumed on an attempt that fails verification (goal back to `open`, approval spent); a fresh
  approval is recorded and the retry succeeds. Two `approval.consumed` events, different
  `approval_id`s, one `agenda_id`; `verify` is ok.
- B16 Red first. B9–B15 fail or error on 75521ed before the implementation commit; the
  implementation commit turns the full suite green.
- B17 Clean bundle (TBQ checklist item 9). No absolute machine paths in the delivered tree:
  `README.md` "Run it" must not name `/workspace/lequtis_v5` (use `cd lequtis_v5` or similar);
  `docs/system4_notes.md` must not name a real account such as `uid:1000:ubuntu` (use
  `uid:1000:worker` or a placeholder). No keys, tokens, passwords or personal data in the tree.

## 5. Systems 5–8 — designs and acceptance tests (build after the gate)

Order: 5 (gate trust) → 6 (memory) → 8a (backup, restore, signed anchor) → 7 (review) → 8b (outbox).
Each is built the same way: red tests first, one commit per system, 42 existing tests stay green.
Nothing here adds an external action; the outbox (8b) is the only place an external send is ever
delivered, and it is operator-run.

### 5.1 System 5 — gate trust (G1–G6)

What it adds on top of §4: the approvals store cannot be created or written by anything the
worker runs, a missing store fails closed, the anchor can be authenticated with a key the worker
does not hold, and the PR gate that guards `main` fails closed.

- Approvals store is opened read-only by the kernel (`file:...?mode=ro` URI); only the operator
  CLI `approve` opens it read-write and creates it (mode 0600) on first use. `init` never creates it.
  The kernel has no write path to the store at all: consumption is the `executions.approval_id`
  column in the main database (§4 rule 2, ruling of 28 Dec), so a reset or edited
  `consumed_execution_id` in the store cannot make an approval reusable.
- Anchor MAC: when `LEQUTIS_ANCHOR_KEY_FILE` is set, `_write_anchor` stores
  `mac = hmac_sha256(key, canonical({events, tip}))` and `verify` recomputes it. Key file must sit
  outside the state directory (refuse if inside). With no key file set, behaviour is as today and
  `verify` reports `anchor_authenticated: false`.
  Fail closed (Oracle, §5 review): with the key file set, an anchor whose `mac` is absent or
  malformed is refused with `anchor_unauthenticated`; and a state directory whose recorded
  `signing` state was on (identity row `anchor_signing = on`) but is now opened without a key file
  is refused with `anchor_unauthenticated` too, unless the operator turns signing off explicitly
  (`anchor-signing off --operator --reason <text>`, recorded as an `anchor.signing` event). Dropping
  the signature field must not be a bypass.
- `tools/pr_gate.py <pr.json>` is a **checklist helper, not a lock** (Oracle, §5 review). It reads a
  PR payload and exits 0 only when all hold: the named reviewer is in `REVIEWERS` (Oracle, Chief of
  Staff, Alan — agents that do not author commits on the branch they review; Q authors, so Q is not
  a reviewer); the reviewed commit equals the PR head; required checks are green; the PR is not
  merged. Any missing field, parse error or exception exits 1 with the reason. It is not identity:
  all agents push through the same GitHub account, and anyone can write a payload that says
  anything. The real control on `main` is GitHub branch protection plus Alan's GO GATE.

Tests (red first):
- G1 Kernel cannot write: `run_once` path has no write handle on `approvals`; attempting to write
  through any kernel function is refused and no row appears. With the approvals file absent, an
  Amber goal goes `awaiting_approval` and stays there (fail closed, not an error crash).
- G2 Store permissions: after the operator's first `approve`, the approvals file mode is 0600 and
  its parent directory is not world-writable.
- G3 Anchor MAC: with a key file, anchor written and `verify` ok; flipping one hex digit of the
  anchor tip or the MAC gives `anchor_mac_mismatch`; a key file path inside the state dir is refused;
  deleting the `mac` field with the key file set gives `anchor_unauthenticated`; reopening a
  signed state dir without the key file gives `anchor_unauthenticated` until the operator turns
  signing off, which appends `anchor.signing` and then verifies as unauthenticated.
- G4 PR gate refusals: an unlisted reviewer refused; a review of an older commit refused
  (`stale_review`); red or missing check refused; merged PR refused; malformed JSON refused
  (exit 1, no traceback).
- G5 PR gate pass: a well-formed payload with an allowed reviewer at head sha, all checks green,
  unmerged, exits 0. The docstring and `--help` say plainly it is a checklist helper, not a lock.
- G6 Suite green from a fresh clone; every new event chained and `verify` ok.
- G7 Operator reopen (closes the parked-goal gap in §6): `reopen <agenda_id> --operator --reason <text>`
  moves a `parked` goal back to `open` and records `goal.reopened` {agenda_id, previous_status,
  operator_reason, ts} in the chain; refused for any other status (`not_parked`) and without
  `--operator --reason` (`operator_decision_required`); an Amber/Red goal reopened still needs a
  fresh approval. Oracle's two points (bea8b76 review): the attempt budget for the new run starts
  from zero, but **no prior attempt is ever erased** — every attempt stays in the events and the
  failure count is computed from them; the verifier accepts a lowered count only when a chained
  `goal.reopened` precedes it (`attempts_without_reopen` otherwise), so a reopen never reads as
  tampering and a reset never hides history; park→reopen can cycle, and that is the operator's
  authority, visible in `events` and in `review`. Red tests: reopen a parked goal and it runs
  again; reopen refused without the operator flag or reason; a `goal.reopened` event appended
  without the operator path is refused (`operator_decision_required` / `reopen_not_operator`).

### System 5 acceptance tests G1–G12 (FROZEN before the system 5 build)

Frozen by Q on 28 Dec 2026 at 17:15 UTC, before any system 5 implementation commit exists. The
sha256 of this section is posted to the group and recorded in the build note; any later edit is
a logged FINDING, not a silent amendment. Red first: the test file must fail or error on 965663f
before the implementation commit. Test file: `tests/test_system5_frozen.py`.

- G1 Kernel cannot write (rule: kernel strictly read-only on the store). Source-level: the
  `run_once` path opens `approvals.db` only through a `mode=ro` URI and no kernel function issues
  INSERT/UPDATE/DELETE/ATTACH against the approvals store. Behavioural: with `approvals.db`
  absent, an Amber goal goes `awaiting_approval` and stays there; `run_once` returns
  `awaiting_approval`, not an exception. With the store 0444 (uid != 0 asserted first) a valid
  approval still claims and succeeds (B9 stays green).
- G2 Store permissions. After the operator's first `approve`, the approvals file mode is 0600 and
  its parent directory is not world-writable; a store path that is a symlink is refused.
- G3 Anchor MAC, signing on. With `LEQUTIS_ANCHOR_KEY_FILE` set to a key file outside the state
  dir: the anchor carries a `mac` field; `verify` is ok and reports `anchor_authenticated: true`.
  Flip one hex digit of the anchor `tip` → `anchor_mac_mismatch`; flip one hex digit of the `mac`
  → `anchor_mac_mismatch`; delete the `mac` field with the key file still set →
  `anchor_unauthenticated`; remove the key file env var on a state dir recorded as signing
  (`anchor_signing = on`) → `anchor_unauthenticated`. A key file path inside the state dir is
  refused (non-zero exit or explicit refusal, no anchor written).
- G4 Signing off is an operator decision. `anchor-signing off --operator --reason <text>` appends
  one `anchor.signing` event and afterwards `verify` succeeds with `anchor_authenticated: false`;
  without `--operator` and a non-blank reason it is refused (`operator_decision_required`).
- G5 No silent downgrade. With signing on, a state dir whose anchor has no `mac` cannot be made to
  pass by running `reanchor`; `reanchor` refuses (`anchor_unauthenticated` / `anchor_mac_mismatch`).
- G6 PR gate refusals (`tools/pr_gate.py <pr.json>`, exit 1 with a reason, no traceback): unlisted
  reviewer; a reviewer who is Q (authors commits, not a reviewer); review of an older commit
  (`stale_review`); red or missing check; merged PR; missing field; malformed JSON.
- G7 PR gate pass. A well-formed payload with an allowed reviewer (Oracle, Chief of Staff or
  Alan) at head sha, all required checks green, unmerged, exits 0. `--help` and the docstring say
  plainly it is a checklist helper, not a lock.
- G8 Operator reopen (G7 above): `reopen <agenda_id> --operator --reason <text>` moves a `parked`
  goal to `open` and appends `goal.reopened` {agenda_id, previous_status, operator_reason, ts};
  refused for any other status (`not_parked`); refused without `--operator` and reason
  (`operator_decision_required`). After reopen the goal runs again; a reopened Amber/Red goal
  still needs a fresh approval. A `goal.reopened` event appended without the operator path is
  refused by `verify` (`reopen_not_operator`). No prior attempt is erased: attempts stay in the
  events, and a lowered attempt count is accepted only after a chained `goal.reopened`
  (`attempts_without_reopen` otherwise).
- G9 Migration. A real v5.6 state dir (965663f: two green goals run, one amber awaiting) opened
  by system 5 code migrates additively, `verify` ok, no event lost, anchor consistent.
- G10 Suite green from a fresh clone; every new event type chained and `verify` ok.
- G11 Negative first. The test file fails or errors on 965663f before the implementation commit;
  the implementation commit turns the full suite green.
- G12 Clean bundle (TBQ checklist item 9): no absolute machine paths, keys, tokens, passwords or
  personal data in the delivered tree; `tests/` and `docs/` included.

### 5.1a System 5 ruling on G9 (Q, 28 Dec 17:40 UTC) — note only; frozen G1–G12 unchanged
- System 5 bumps no schema revision. `SCHEMA_REVISION` stays `lequtis-os-kernel-5.6`; the pinned
  assertion in the frozen `tests/test_system4.py` is not edited. Reopen's attempt count and the
  anchor-signing state are carried without a main-DB schema change (attempts reconstructed from
  chained `execution.failed` / `goal.reopened` events; anchor state in the existing identity table).
- G9 therefore reads: a real v5.6 state dir (965663f) opened by system 5 code is accepted as-is,
  `verify` ok, every event intact, anchor consistent, and no `schema.migrated` event is appended.
- One-way import rule (Oracle, 17:57 UTC): `core/lequtis.py` must not import `operator_tool` or
  spawn it (no subprocess call to it); `operator_tool` imports the kernel, never the reverse. G1's
  AST check only sees `sqlite3.connect` inside the kernel, so the fresh verifier greps for this
  rule and records it as part of G1 acceptance.
- `tools/pr_gate.py` JSON shape (Kimi's proposal, accepted): `{"reviewer", "review_commit",
  "head_sha", "merged", "required_checks": [...], "checks": {name: conclusion}}`. Exit 0 with
  `{"ok": true}` only if reviewer is Oracle, Chief of Staff or Alan, `review_commit == head_sha`,
  every required check is `success`, and `merged` is false; otherwise exit 1 with
  `{"ok": false, "reason": ...}`, reason `stale_review` on a commit mismatch.

### 5.2 System 6 — memory (M1–M6)

Memory rows gain a lifecycle. `memory` gains `status TEXT NOT NULL DEFAULT 'active'`
(`active | superseded | forgotten`), `superseded_by TEXT`, `content_sha256 TEXT`.

- Kinds: `semantic` (`remember:`), `note:<label>` (`note`), `episodic` (`log: <text>` — a dated
  record of something that happened; criterion `memory_equals` with kind episodic). `log:` is a
  memory write, so it comes under the same recorded ruling as `remember:` (option b, §4) and its
  three conditions explicitly — Green only while memory stays host-local and read only by recall,
  Amber the moment a second OS principal or a redaction rule exists. It always appends (two
  identical logs at different times are two events) and is never deduplicated; supersede applies
  only to `note:<label>`.
- Supersede: a new `note <label>: <text>` whose kind is active supersedes the previous active row
  of the same kind: old row `status='superseded'`, `superseded_by=new id`, one `memory.superseded`
  event. `remember:` of text already active is a no-op success: no new row, event `memory.unchanged`.
- Forget: `forget: <exact text>` matches an active row by content hash, sets `status='forgotten'`,
  blanks the content (stored as empty string, hash kept), sets `PRAGMA secure_delete=ON` and runs
  a WAL checkpoint, and appends `memory.forgotten`. That is **logical erasure, not forensic
  erasure**: old bytes can survive in backups and on storage media, and the design says so. Forgetting
  is deletion, so it is **Red** and needs a gate approval from a different principal (§4); on a
  single-user host it stays `awaiting_approval`. Criterion `memory_forgotten`.
- Lifecycle is reconstructed, not trusted (Oracle, §5 review): the verifier rebuilds every row's
  expected status and `superseded_by` from the `memory.*` events in the chain (created,
  superseded, forgotten, unchanged) and fails on any row that disagrees (`memory_status_mismatch`).
  A criterion on one row does not protect the others.
- Recall reads active rows only; `memory_present` requires `status='active'`.
- Only `recall` (and `forget`'s own match) may read memory; any future action that reads memory is
  Amber at minimum (the recorded condition on `remember:`).

Tests (red first):
- M1 Kinds: `log: met Alan at noon` stores kind episodic and verifies; `recall:` finds it; a second
  identical `log:` appends a second row (no dedup), and `log:` declares its risk in the registry.
- M2 Supersede: two `note todo: ...` goals leave one active row, the first superseded, one
  `memory.superseded` event; `recall` of the old text fails closed (`memory_absent`).
- M3 Remember idempotent: same `remember:` twice leaves one active row and a `memory.unchanged` event.
- M4 Forget is Red: with no approval it is `awaiting_approval` and memory unchanged; with a
  test-injected distinct approver the row is forgotten, its content blanked, `recall` no longer
  finds it, `verify` ok.
- M5 Lifecycle guard: a superseded or forgotten row cannot be superseded again or returned by
  recall; a direct SQL edit of one row's status is caught because the verifier reconstructs
  expected status from the `memory.*` events and rejects any disagreement (`memory_status_mismatch`).
- M6 Suite green; schema change bumps `SCHEMA_REVISION` to `lequtis-os-kernel-5.7` (5.6 is taken
  by system 4) with a real migration (add columns, record `schema.migrated` kind `additive`) that
  still verifies the chain against the existing anchor first, as in v5.5.2.

### System 6 acceptance tests M1–M14 (FROZEN before the system 6 build)

Frozen by Q on 28 Dec 2026 at 17:20 UTC, before any system 6 implementation commit exists. The
sha256 of this section is posted to the group and recorded in the build note; any later edit is a
logged FINDING. Red first: `tests/test_system6_frozen.py` must fail or error on the system 5 tip
before the implementation commit. Schema: `SCHEMA_REVISION` becomes `lequtis-os-kernel-5.7` (5.6
is already taken by system 4); migration 5.6 → 5.7 is additive and verifies the chain against the
existing anchor first, as v5.5.2 did.

- M1 Kinds and log. `log: met Alan at noon` stores kind `episodic`, verifies (`memory_equals`
  over kind episodic) and `recall:` finds it; a second identical `log:` appends a second row (no
  dedup); `log` is in `ACTIONS` and declares its risk in `ACTION_RISK` (green under the recorded
  option-b ruling, same three conditions).
- M2 Supersede. Two accepted `note todo: <a>` then `note todo: <b>` leave one active row (b), the
  first `status='superseded'`, `superseded_by` = the new row's id, exactly one
  `memory.superseded` event; `recall: <a>` fails closed (`memory_absent`); `recall: <b>`
  succeeds.
- M3 Remember idempotent. The same `remember:` accepted twice leaves one active row and appends
  one `memory.unchanged` event on the second run; the goal still completes.
- M4 Forget is Red. `forget: <exact text>` is registered with risk red: with no approval it goes
  `awaiting_approval`, memory unchanged, no `memory.forgotten`; with a test-injected distinct
  approver (recorded approval) the row is `status='forgotten'`, its content is blanked (empty
  string, `content_sha256` kept), `memory.forgotten` appended, `recall` of that text fails
  closed, `verify` ok.
- M5 Lifecycle guard. A superseded or forgotten row cannot be superseded again and is never
  returned by recall; a direct SQL edit of one row's status (or superseded_by) is caught because
  `verify` reconstructs each row's expected status and superseded_by from the `memory.*` events
  and fails `memory_status_mismatch` on any disagreement.
- M6 Migration. A real v5.6 state dir (system 4/5 tip with rows in memory) opened by system 6
  code migrates additively to 5.7: existing rows get `status='active'` and a matching
  `content_sha256`, `verify` ok, no event lost, no data altered.
- M7 Recall active only. `memory_present` requires an active row; a forgotten row with the same
  hash is not found.
- M8 Content hash. Every accepted memory row carries `content_sha256 = sha256(content)`; a row
  whose stored hash disagrees with its content (direct SQL edit) fails `verify`
  (`memory_hash_mismatch` or `memory_status_mismatch`).
- M9 No second reader. Source-level: the only kernel actions that read `memory` content are
  `recall` and `forget`'s own match; any other action reading memory is at least amber (test the
  registry/risk table, not prose).
- M10 Secrecy hygiene on forget: the forgotten row's content is not present in the `events`
  payloads of `memory.forgotten` (the event carries the id and hash, not the text).
- M11 Suite green from a fresh clone; every new event type chained and `verify` ok; existing
  tests stay green.
- M12 Red first: the frozen file fails or errors on the system 5 tip before the implementation
  commit.
- M13 Clean bundle: no machine paths, keys, tokens, passwords or personal data in the tree.
- M14 No new external action: `forget:` and `log:` are local actions; external verbs remain
  refused before any act as in system 3.

### 5.2a System 6 design rulings (Q, 28 Dec 17:22 UTC) — notes only; frozen M1–M14 unchanged
- Forget scope: `forget: <exact text>` matches **every** active row whose `content_sha256` equals
  sha256 of the given text, and forgets all of them, appending one `memory.forgotten` per row
  (Oracle point 2). If none match, the goal fails closed `memory_absent` and nothing is appended.
- Supersede only on acceptance: the old note is marked superseded in the same transaction as the
  accepted insert of the new one. If the new note is not accepted, the old row stays active
  (Oracle point 3).
- M8 applies to **active** rows: `content_sha256 = sha256(content)`. A forgotten row keeps the hash
  of its original content with content blanked; `verify` checks that kept hash against the hash
  recorded in its `memory.created` event, not against the empty string. A superseded row keeps its
  content and hash.
- Recorded limit of forget (Oracle point 1, CoS point 2): `forget:` blanks the memory row and the
  `memory.forgotten` event carries only id and hash, but the immutable chain is not rewritten. The
  same text can remain in `agenda.title`, the `goal.created` payload, `tasks`, and any other event
  that quoted it. `forget:` is logical erasure of the memory row, not redaction of history; docs
  must say so.
- M5 reconstruction also covers `memory.unchanged` (no status change) and the migration backfill:
  rows that predate 5.7 and have no `memory.created` event are treated as backfilled active rows
  whose `content_sha256` is taken from their stored content at migration.
- M6: a pre-5.7 row that has a `state.updated` but no `memory.created` event is accepted as
  backfilled active; `verify` does not fail it for the missing event.
- FINDING S6-1 (Q, 28 Dec 20:27 UTC): frozen M10 scanned the whole `memory.forgotten` payload
  for "4321", including the three random uuids (memory_id, execution_id, correlation_id); a uuid
  containing "4321" failed one full run for no code reason. The test now scans content-bearing
  fields only and pins the payload keys to those four. Frozen M1–M14 section unchanged
  (2517b971); amended test file sha256 posted to the group.
- Migration trust boundary (Oracle, 17:23 UTC): accepting pre-5.7 rows with no `memory.created`
  event as backfilled means `verify` cannot tell a backfilled row from one hand-inserted into the
  old database before migration. That is accepted for carrying old memory forward, and
  `docs/system6_notes.md` must state it as the migration's trust boundary (same class as the anchor
  stored beside the database).
- Note-label scope (Q, 18:50 UTC; applied in r2): only notes of the same label supersede each
  other. `note:<label>` kinds are independent: `note todo: a` then `note shopping: b` leaves both
  active with no `memory.superseded`; a later `note todo: c` supersedes only the active `note todo:`
  row. Pinned in `tests/test_system6_extra.py`; frozen M1–M14 unchanged.
- Trust-boundary wording (Oracle, refined 18:56 UTC): the limit covers any active row that has no
  `memory.created` event, on a migrated database or one created at 5.7 — not only pre-5.7 rows. A
  per-database flag that would refuse such rows is noted as a future tightening, out of scope here.
- `prior_failure` reporting (Q, 18:56 UTC, after CoS's probe): when a goal fails `memory_absent` and
  a later goal returns a non-idle result in the same `run_once` call, the returned dict carries
  `prior_failure` {agenda_id, status, reason} taken from the earlier failure; the failed goal stays
  open with its attempt counted, and a spent red approval needs a fresh approval to retry.
  Single-goal behaviour is unchanged (M7). Pinned in `tests/test_system6_extra.py`.

### 5.3 System 8a — backup, restore, signed anchor (S1–S5)

- `backup --to <dir>`: destination must be outside the state directory (refused otherwise) and
  empty or absent; copies the database with SQLite's online backup API to a temp file, fsyncs and
  renames; copies `anchor.json`; writes `manifest.json` {events, tip, anchor_sha256, db_sha256,
  created}. The backup is then opened and verified against its own anchor before success is reported.
- `restore --from <dir> --to <newdir>`: refuses a non-empty destination; restores db, anchor and
  manifest; runs `verify`; reports ok only if the chain reproduces the backup's anchor.
- Isolated restore test: the restore is verified in a throwaway directory with no access to the
  original state; a goal then runs and `verify` is ok.
- Off-host: the kernel never uploads. The operator copies the backup directory off-host; the signed
  anchor from 5.1 lets the far side detect a rewritten chain.

Tests (red first):
- S1 Backup refuses a destination inside the state dir and a non-empty destination.
- S2 Round trip: state with several goals → backup → delete state dir → restore to a new dir →
  `verify` ok, counts equal, a new goal runs and `verify` still ok.
- S3 Tampered backup: editing one event in the backup db makes backup's own verification and the
  restore refuse (`hash_mismatch` or `anchor_mismatch`).
- S4 Manifest: db_sha256 and anchor_sha256 match the copied files; a manifest mismatch refuses restore.
- S5 Suite green.

### System 8a acceptance tests S1–S5 (FROZEN before the system 8a build)
Frozen by Q on 28 Dec 2026 at 17:55 UTC, before any system 8a implementation commit exists. The
sha256 of this section is posted to the group; any later edit is a logged FINDING. Red first: the
test file must fail or error on the system 5 tip before the implementation commit. Test file:
`tests/test_system8a_frozen.py`.
Interface fixed here: both commands live on `core/lequtis.py` (the kernel CLI). `backup --to <dir>`
and `restore --from <dir> --to <newdir>` each print one JSON object on stdout, exit 0 on success
(`{"ok": true, ...}`) and exit 1 on refusal (`{"ok": false, "reason": "<token>", ...}`), never a
traceback. `LEQUTIS_STATE` names the live state dir for `backup`; `restore` writes `--to` as a new
state dir and does not read or write the live one. Backup dir files: `lequtis.db`, `anchor.json`,
`manifest.json`. Neither command appends any event to the live chain.
- S1 Refusals. `backup --to <state dir>` and `backup --to <state dir>/sub` are refused with reason
  `dest_inside_state` and leave no file behind in the state dir. `backup --to <existing dir with a
  file in it>` is refused with `dest_not_empty` and the existing file is untouched. `restore --to
  <non-empty dir>` is refused with `dest_not_empty` and nothing in it is changed.
- S2 Round trip. State with two green goals run to success and one amber goal awaiting approval:
  `backup --to <fresh dir>` exits 0 and the live state's event count is unchanged by it; delete the
  original state dir completely; `restore --from <backup> --to <newdir>` exits 0; with
  `LEQUTIS_STATE=<newdir>`, `verify` is ok, the events count and agenda row count equal the backup's,
  and a new green goal then runs and `verify` is still ok. Signed variant: with
  `LEQUTIS_ANCHOR_KEY_FILE` set to the key outside the state dir, the backup copies `anchor.json`
  including its `mac`; restoring with the same key env gives `verify` ok and
  `anchor_authenticated: true`; restoring without the key gives `anchor_unauthenticated`.
- S3 Tampered backup. (a) Change one event payload in the backup `lequtis.db` directly →
  `restore` exits 1, `ok` false, reason in {`manifest_mismatch`, `hash_mismatch`,
  `anchor_mismatch`, `anchor_not_a_prefix`}. (b) Do the same edit and also rewrite
  `manifest.json` `db_sha256` to the tampered file's sha256 → `restore` still exits 1 with reason
  in {`hash_mismatch`, `anchor_mismatch`, `anchor_not_a_prefix`, `anchor_mac_mismatch`}: the
  manifest alone is not enough to bless a rewritten chain. (c) Delete one event row from the
  backup db and update `db_sha256` → `restore` exits 1, reason in {`hash_mismatch`,
  `anchor_mismatch`, `anchor_not_a_prefix`}.
- S4 Manifest. After a good backup `manifest.json` has `events`, `tip`, `anchor_sha256`,
  `db_sha256`, `created`; `db_sha256` equals sha256 of the backup `lequtis.db` file bytes and
  `anchor_sha256` equals sha256 of the backup `anchor.json` bytes; `events` and `tip` equal
  `verify`'s on the live state. Editing `manifest.json` `db_sha256`, `anchor_sha256`, `events` or
  `tip` (one at a time, each to a well-formed wrong value) → `restore` exits 1 with
  `manifest_mismatch`. A missing `manifest.json` → exit 1, reason `manifest_mismatch`.
- S5 Suite green and clean: full suite green from a fresh clone of the delivered tree, and no
  machine path or secret in the delivered files (same scan as G12).

### 5.3a System 8a design notes (Q, 28 Dec 18:07 UTC, on Oracle's review) — frozen S1–S5 unchanged
- Without a signing key the manifest and anchor sit beside the database: an adversary who rewrites
  the db, anchor and manifest together passes S3(b) only if the anchor is naive. The real defence
  is the signed anchor with the key held outside the state dir (system 5). `docs/system8a_notes.md`
  must say so.
- The backup db is the single self-contained file written by SQLite's online backup API; no `-wal`
  or `-shm` file is copied, and `db_sha256` is the sha256 of that file's bytes.
### 5.3b System 8a rulings after the build (Q, 28 Dec 19:29–19:36 UTC) — notes only; frozen S1–S5 unchanged
- Extra coverage (Oracle's five gaps) goes in `tests/test_system8a_extra.py`, non-frozen, after
  S1–S5 are green: refused restore leaves `--to` absent or empty and the backup byte-identical;
  signed backup restored with a wrong key is refused; a spliced backup (db from A, anchor from B,
  manifest hashes recomputed) is refused; missing or broken inputs give clean JSON, exit 1, no
  traceback; backup leaves the live `anchor.json` bytes unchanged.
- Restoring a signed backup without a key is refused at restore with `anchor_unauthenticated`
  and writes no state directory (the alternative branch the frozen test allows is not taken).
  A wrong key is refused `anchor_mac_mismatch`.
- `approvals.db` and `artifacts/` are outside the backup; the backup is the kernel database, the
  anchor and the manifest. The kernel never uploads a backup; moving it off-host is the operator's
  job. Restoring over live state is a deliberate operator action outside the command.
- Line numbers: the five frozen sections were cited at d1080e3 numbering (G 347–395, M 458–506,
  S 556–595, R 622–658, O 711–763). After the §5.2a notes they sit at G 347–395, M 458–506,
  S 568–607, R 634–670, O 723–775 with identical text; the section sha256 is the anchor.
- At commit 938bb83 the same five sections sat at G 347–395, M 458–506, S 568–607, R 651–687,
  O 740–792 (text unchanged, hashes unchanged: R 441ab421, O aabb5c6e). Later notes inserts
  shift line numbers again; the section sha256 is the anchor, never the line number.

### 5.4 System 7 — nightly review (R1–R4)

`review` is read-only over `agenda`, `tasks`, `executions`, `memory` and `events`. It reads events
after the last `review.closed` marker up to the tip, counts them by type, lists open items
(awaiting_approval, parked, anchor lag, expired approvals unconsumed) and writes a JSON report to
`state/reviews/<utc-date>.json` (0600, O_EXCL; a second run the same day writes `-2`), then appends
`review.closed` {from_seq, to_seq, events, report_sha256}. Scheduling the nightly run (cron or
systemd timer) is host setup, not kernel code; the command itself is the deliverable.

Tests (red first):
- R1 Empty history: review on a fresh state writes a report with zero counts, `review.closed`
  chained, `verify` ok.
- R2 Mixed history: after a success, a rejection that parked, and an awaiting_approval goal, the
  report lists exactly those items and counts match the events.
- R3 Incremental and non-overlapping: a second review covers only events after the first
  `review.closed`; no event is counted twice or skipped; report_sha256 matches the file.
- R4 Read-only: review changes no agenda, task, execution or memory row.

### System 7 acceptance tests R1–R5 (FROZEN before the system 7 build)
Frozen by Q on 28 Dec 2026 at 17:57 UTC, before any system 7 implementation commit exists. The
sha256 of this section is posted to the group; any later edit is a logged FINDING. Red first: the
test file must fail or error on the system 8a tip before the implementation commit. Test file:
`tests/test_system7_frozen.py`.
Interface fixed here: `review` runs as `core/lequtis.py review` (kernel CLI), prints one JSON object
on stdout and exits 0 on success. Report files are `reviews/<utc-date>.json` inside the state dir
(UTC date YYYY-MM-DD), mode 0600, created with O_EXCL; a second review on the same UTC date writes
`reviews/<utc-date>-2.json`, then `-3.json`, and so on. The report is a JSON object with at least
`from_seq`, `to_seq`, `events`, `counts` (event type → count for the covered range) and `items`
(a list of open items, each with a `kind`). `items` kinds: `awaiting_approval`, `parked`,
`anchor_lag`, `approval_expired_unconsumed`. `review.closed` payload: {from_seq, to_seq, events,
report_sha256}. `from_seq` is the seq of the last `review.closed` event, or 0 when none exists;
`to_seq` is the tip seq at the moment of the review; `events` is to_seq − from_seq.
- R1 Empty history: on a fresh state dir `review` exits 0; a report file exists at
  `reviews/<utc-date>.json` with mode 0600; `events` is the number of events before the review
  (≥ 0), `counts` matches the events in range, `items` is empty; exactly one `review.closed` event
  is appended with report_sha256 equal to sha256 of the report file bytes; `verify` is ok.
- R2 Mixed history: after one green goal run to success, one goal rejected until parked (forced
  reject), and one amber goal awaiting approval: the report's `items` lists exactly one
  `parked` item for the parked goal and one `awaiting_approval` item for the amber goal (each
  carrying `agenda_id`), and `counts` equals the actual count per event type in the range. A
  second review on the same day writes `reviews/<utc-date>-2.json` (not overwriting the first
  report, whose bytes are unchanged) and the two `review.closed` events have distinct
  report_sha256 values.
- R3 Incremental and non-overlapping: with reviews taken at three points (after goal A, after goal
  B, after goal C), each review's `from_seq` equals the previous `review.closed` seq and its `to_seq`
  is strictly greater; the union of the three covered ranges is contiguous with no event counted
  twice and none skipped; for each review, report_sha256 equals sha256 of the report file bytes,
  and the report's `counts` summed equals its `events`.
- R4 Read-only on state tables: a review changes no row in `agenda`, `tasks`, `executions` or
  `memory` — every row's full column set is identical before and after (dumped and compared), and
  the only new event is `review.closed` (plus any `outbox.gap` where the outbox rules say one is
  due). `verify` is ok after the review.
- R5 Suite green and clean: full suite green from a fresh clone of the delivered tree, and no
  machine path or secret in the delivered files (same scan as G12).

### 5.4a System 7 design notes (Q, 28 Dec 18:07 UTC, on Oracle's review) — frozen R1–R5 unchanged
- The review report carries counts, event types and ids only: never memory content, never task
  payloads or goal arguments. Only `recall` may read memory content (M9); the review reads the
  `events` table's type and ids, `agenda.status`, `executions.status` and similar metadata.
- R3 range arithmetic (Q ruling, 28 Dec 20:22 UTC, FINDING S7-1, before any implementation):
  ranges are half-open (from_seq, to_seq]: counts cover events with seq strictly greater than
  from_seq up to and including to_seq. from_seq is the seq of the previous review.closed, which
  is appended right after the previous tip, so next from_seq == previous to_seq + 1. The frozen
  text above says from_seq equals the previous review.closed seq; that is the rule. Kimi's first
  test file misread it as previous to_seq (impossible together with its own closed[i].seq ==
  to_seq + 1 check) and stored the payload dict where the report path was meant. Amended test
  file: lines 228, 240, 248 and the docstring convention, sha256 8b2c5313… (was aa06007e…);
  R1, R2, R4, R5 unchanged. The frozen section is not edited.

### 5.5 System 8b — outbox (O1–O5)

The outbox is the only path by which anything leaves the machine, and `run_once` never delivers.
Table `outbox(id, agenda_id, goal_sha256, action, payload, idempotency_key, state, attempts,
created, delivered_at, receipt)`. Failure model chosen and recorded: **at-most-once with a
recorded gap**. An approved external goal, at claim, writes its outbox row `pending` in the same
transaction as `approval.consumed`. An operator-run `deliver` sends a pending row through the one
registered external adapter and records the provider's receipt, `outbox.delivered`. A row still
`pending` at the next claim after its own, or at `review.closed`, is reported as a gap (`outbox.gap`
event, listed by review) and is never auto-resent. `verify` never writes; `review` writes only its
own `review.closed` (and an `outbox.gap` where due). A pending row that is simply waiting for the
operator's `deliver` is not a gap until the next claim or `review.closed` (Oracle, §5 review). The verifier learns the provider's truth from outside the outbox: a
provider-signed receipt file, a signed webhook, or a read-back call through the adapter — never a
receipt the outbox wrote for itself. No external adapter is registered in v5; the outbox is built
and tested against a fake provider only.

Tests (red first):
- O1 An approved external goal writes exactly one pending outbox row and nothing is sent by `run_once`.
- O2 `deliver` sends once and records the receipt; a second `deliver` of the same row is refused
  (`already_delivered`) and the fake provider shows one call.
- O3 Crash between claim and delivery: the row stays pending; `verify` leaves the chain untouched;
  the next claim after it (or `review.closed`) records `outbox.gap`; nothing is resent; review lists it.
- O4 An outbox row without a consumed approval cannot be delivered (`no_approval`).
- O5 A receipt the fake provider's signed record does not confirm is rejected by the verifier
  (`receipt_unconfirmed`); a receipt only the outbox itself stored is not evidence.

### 5.5a System 8b design ruling: the delivery crash window (Q, 28 Dec 18:07 UTC, on Oracle's review)
Recorded before the system 8b build; O1–O6 stay as frozen and O7 below is added.
- At-most-once needs a durable attempt marker. `deliver` first records `state='attempt_recorded'`
  (and `attempts = attempts + 1`) in a committed transaction, then calls the adapter, then in one
  transaction stores the receipt and appends `outbox.delivered`. If the process dies after the
  provider accepted but before the receipt commits, the row is left `attempt_recorded`.
- A second `deliver` of an `attempt_recorded` row consults the provider ledger (Oracle refinement,
  18:10 UTC): ledger shows the idempotency_key → reconcile from the ledger (store that receipt,
  append `outbox.delivered`, `reconciled: true`) without calling the adapter again; ledger answers
  clearly that there is no entry → nothing was sent, so resend once with the same idempotency_key;
  ledger missing, unreadable or its signature invalid → refuse `delivery_in_doubt`, retry later.
  Adapters must also be idempotent on `idempotency_key` (a provider requirement recorded in the
  docs; the fake provider in tests deduplicates on it).
- O7 (frozen here): with a fake adapter that appends to its ledger and then raises (simulating a
  crash after the provider accepted), `deliver` returns ok false (`adapter_failed` or similar), the
  row is `attempt_recorded`, and a second `deliver` does not call the adapter again: it reconciles
  from the ledger (ok true, receipt recorded, one `outbox.delivered`, ledger shows one call).
  With an adapter that raises before the ledger records anything, a second `deliver` resends once
  with the same key and succeeds (ledger shows one call, `attempts` 2). With the ledger path or key
  unreadable, a second `deliver` returns ok false `delivery_in_doubt` and calls nothing. `verify` is
  ok after reconciliation or a successful resend.
### System 8b acceptance tests O1–O6 (FROZEN before the system 8b build)
Frozen by Q on 28 Dec 2026 at 17:59 UTC, before any system 8b implementation commit exists. The
sha256 of this section is posted to the group; any later edit is a logged FINDING. Red first: the
test file must fail or error on the system 7 tip before the implementation commit. Test file:
`tests/test_system8b_frozen.py`.
Interface fixed here:
- External action: an `ACTIONS[name]` entry carrying `"external": True`. An external action is at
  least amber; the shipped registry has none.
- Fake provider (test only, never in the delivered tree's runtime path): adapter callable
  registered as `lequtis.OUTBOX_ADAPTERS[name]`. The provider keeps its own signed ledger at the
  path in env `LEQUTIS_PROVIDER_LEDGER`, outside the state dir, keyed by the key file in
  `LEQUTIS_PROVIDER_KEY_FILE` (also outside the state dir). Each call the adapter receives appends
  one ledger entry {idempotency_key, payload_sha256, receipt_id, ts} with an HMAC-SHA256 `sig`
  under the provider key, and returns {receipt_id, idempotency_key, ts}. The adapter keeps its own
  call count in the ledger; the outbox cannot write the ledger.
- Outbox row columns as in §5.5. `idempotency_key` is the execution's correlation id. `payload` is
  the sealed args JSON. At claim of an approved external goal, `run_once` writes the row `pending`
  in the same transaction as `approval.consumed`; `run_once` never calls an adapter.
- Deliver: `operator_tool.deliver(outbox_id)` returns a dict {ok, reason?}. Refusals: unknown id →
  `unknown_outbox_row`; state delivered → `already_delivered`; no execution with a consumed,
  chained approval for the row's agenda_id and goal_sha256 → `no_approval`; no adapter registered
  for the action → `no_adapter`. On success it calls the adapter once, stores the receipt and
  appends `outbox.delivered` {outbox_id, agenda_id, idempotency_key, receipt} in one transaction.
- Gap: a row still `pending` when a later approved external goal is claimed, or when `review.closed`
  is appended, gets one `outbox.gap` event {outbox_id, agenda_id, idempotency_key} and is never
  auto-resent. A pending row waiting for the operator is not a gap until then.
- Verify reads the provider ledger from `LEQUTIS_PROVIDER_LEDGER` / `LEQUTIS_PROVIDER_KEY_FILE`
  (never from the outbox): every `outbox.delivered` event's receipt must match a validly signed
  ledger entry with the same receipt_id and idempotency_key, else `receipt_unconfirmed`.
- O1: an approved external goal (amber, adapter registered, fake provider) run with `run_once`
  writes exactly one `outbox` row `pending` with the execution's correlation id as
  idempotency_key, the approval is consumed, the goal is not reported delivered, and the provider
  ledger shows zero calls.
- O2: `deliver(row)` returns ok true, records the receipt, appends one `outbox.delivered`, the
  ledger shows exactly one call; a second `deliver` of the same row returns ok false with
  `already_delivered` and the ledger still shows one call; `verify` is ok.
- O3: a pending row (claimed, never delivered) followed by another approved external goal being
  claimed → the earlier row gets exactly one `outbox.gap`, the ledger shows no call for it, the
  row stays `pending`, and a review report lists the gap. The same holds when the trigger is
  `review.closed` instead of a later claim. `verify` before the gap event leaves the chain
  untouched (same event count, ok).
- O4: an `outbox` row inserted directly (no consumed approval for its agenda_id) → `deliver`
  returns ok false with `no_approval`, ledger zero calls, no `outbox.delivered`. A row whose
  approval.consumed exists in the chain but has no execution carrying that approval_id is also
  `no_approval`.
- O5: after a good deliver, editing the stored receipt (or the `outbox.delivered` receipt) to a
  receipt_id the provider ledger does not confirm → `verify` fails `receipt_unconfirmed`. Removing
  the ledger or key env on a state with a delivered row → `verify` fails `receipt_unconfirmed`.
  A receipt that only the outbox stored (row marked delivered by SQL, forged `outbox.delivered`
  via the kernel's own `_append_event`, nothing in the ledger) → `receipt_unconfirmed`.
- O6: full suite green from a fresh clone of the delivered tree, and no machine path or secret in
  the delivered files (same scan as G12).

## 6. Known gaps (do not paper over)

- The anchor lives beside the database; a principal who can write the whole state directory can
  rewrite everything and still verify ok. See THREAT_MODEL.md.
- A goal whose verification keeps failing was uncapped until v5.4.2; the attempt cap now counts
  crashes, rejections, unsupported actions and errors alike. Do not regress it to a crash-only count.
- The operator flag for `reanchor` is only as trustworthy as who can run the CLI: anyone who can
  run it as the operator can reanchor, or kill a worker three times to park a goal. That is the
  boundary of the threat model, recorded in THREAT_MODEL.md, not a defect to fix in the cap.
- A parked goal has no CLI to reopen it yet; reopening is an operator decision, designed as G7 in
  §5.1.
- `recall:` treats "not found" as failure (`memory_absent`). If a valid "nothing there" answer is
  wanted, that is a separate criterion type.
- No outbox yet for side effects outside the database (there are none yet, so nothing to lose).
- No backup/restore or isolated restore test yet (designed in §5.3).
- No approval gate yet: system 4 is designed (§4) and being built by Kimi K3; systems 5–8 are designed (§5) and not built.
- The `remember:` decision is conditional: it becomes Amber when a second OS principal exists or a redaction rule is added.

Evidence label on everything until it runs on the real host: `LOCAL PROOF, NOT LIVE VPS VERIFIED`.
