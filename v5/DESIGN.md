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
- M6 Suite green; schema change bumps `SCHEMA_REVISION` to `lequtis-os-kernel-5.6` with a real
  migration (add columns, record `schema.migrated` kind `additive`) that still verifies the chain
  against the existing anchor first, as in v5.5.2.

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
