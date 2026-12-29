# LeQutis v5.7 — skeleton with senses, actions, an approval gate, gate trust, memory lifecycle and nightly review

Built like a human: skeleton first, then systems added one at a time.
This is the skeleton only. Each later system plugs into it without changing the spine.

## The spine (one path, one chain)

    GOAL -> TASK -> EXECUTION -> STATE -> AUDIT

`run_once()` is the only way work happens:

1. **Goal** — claims the oldest `open` row in `agenda` whose risk is Green, or whose Amber/Red goal has a valid approval on file (see the approval gate below).
2. **Task** — writes a `tasks` row whose payload fixes the acceptance criterion *before* any work.
3. **Execution** — writes an `executions` row with a fresh `correlation_id`, performs the one
   supported action, writes an artifact (`O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600) and a one-time
   verifier challenge.
4. **State** — a separate process (`core/verifier_main.py`) checks the criterion against the
   artifact and the staged memory row (`memory_staging`). The criterion is sealed at claim time
   (SHA-256 in the execution row and in a chained event), so editing the task payload fails.
   The verifier never reads the worker's self-report, and the parent cross-checks the verifier's
   stdout against the verifier's own `verifier_observations` row before accepting it. Memory is written only on `accepted`:
   execution `succeeded`, task `completed`, goal `complete`. On rejection the staged row is
   deleted, nothing reaches memory, and the goal returns to `open` while it is under the
   attempt cap (3 failed attempts of any kind park the goal).
5. **Audit** — every step appends to a SHA-256 hash-chained `events` table
   (`goal.created`, `goal.claimed`, `goal.awaiting_approval`, `task.created`, `execution.started`, `execution.acted`,
   `execution.verified`, `state.updated`, `audit.closed`, `approval.recorded`, `approval.consumed`, `approval.refused`,
   `schema.migrated`, or `execution.failed`), plus `criterion.sealed` at claim time.
   The chain tip is also anchored in `anchor.json` outside the database, so truncation fails `verify`.

## Supported actions (system 3, v5.5)

- `remember: <text>` — writes one memory row (kind `semantic`), verified by `memory_equals`.
- `note <label>: <text>` — writes a labelled note (kind `note:<label>`), verified by `note_equals`
  (kind, label and text are all sealed at claim time).
- `recall: <text>` — a read-only sense over persisted memory (active rows only): no staging row,
  verified by `memory_present`; fails closed (`memory_absent`) when nothing matches.
- `log: <text>` — a dated episodic record (kind `episodic`, green under the option-b ruling),
  verified by `memory_equals` over kind episodic; always appends, never deduplicates.
- `forget: <exact text>` — red: needs a gate approval from a different principal. On acceptance
  it marks every active row whose `content_sha256` equals sha256 of the text `forgotten`, blanks
  its content to `''` (hash kept), appends one `memory.forgotten` per row (id and hash only) and
  runs `PRAGMA secure_delete = ON` with a WAL checkpoint. No match fails closed `memory_absent`.
  Logical erasure of the memory row, not redaction of the chain (see docs/system6_notes.md).
- External verbs (`send`, `email`, `buy`, `order`, `pay`, `call`, `post`, `delete`, `publish`,
  `upload`, `transfer`, `book`, `subscribe`, `deploy`, `run`, ...) are refused by parse before
  any act: goal `parked`, no staging, no artifact, `execution.failed` carries
  `refused: external_side_effect` and the verb. The approval gate (below) does not change that: an external
  verb is still not a registered action, so it never runs.
- Anything else fails closed and is **parked**: task `failed`, execution `failed`, goal `parked`,
  no memory row, and the next open goal runs (no head-of-line blocking).
## Approval gate (system 4, v5.6)
Every registered action declares a risk at registration, in the `ACTION_RISK` table beside `ACTIONS`
(Green: `remember`, `note`, `recall`; anything registered without a declared risk is treated as Amber,
fail closed). Amber is messages, spend, bookings, memory writes; Red is legal, tax, health, identity,
contracts, large spend, deletion. A goal's `action`, `risk` and `goal_sha256`
(`sha256(canonical({agenda_id, title, action, risk, accept}))`) are sealed into the `agenda` row and its
`goal.created` event at creation time; the registry's risk, not the stored row, decides the gate.

`run_once()` never claims an Amber or Red goal without a valid approval. It marks the goal
`awaiting_approval`, appends `goal.awaiting_approval` (or `approval.refused` when an approval on file is
bad), writes no task and no execution, and moves on to the next open goal; the refused approval does not
count toward the attempt cap. An approval is valid only if it is for the same `agenda_id`, its
`goal_sha256`, `action` and `risk` equal the sealed ones, it is not expired, it is not consumed, and the
approver's OS principal differs from the worker's recorded principal. Refusal reasons:
`approval_goal_mismatch`, `approval_expired`, `approval_already_consumed`, `approval_same_principal`,
`approval_unrecorded`.
An approval is valid only if its id appears in a chained `approval.recorded` event with the same
`goal_sha256`, agenda and approver (otherwise `approval_unrecorded`): the store is the operator's
declaration, the chain is the record. Consumption lives in the main database: a valid approval is
recorded as `executions.approval_id` in the same transaction as `goal.claimed`, with an
`approval.consumed` event; the kernel holds only a read-only handle on the approvals store and never
writes to it. Consumed means any `executions` row carries that `approval_id` (or, legacy,
`approvals.consumed_execution_id` is set). Each execution records `worker_principal` (`uid:<uid>:<name>`).
`verify` keys on `approval_id`: it fails `approval_unrecorded` when an `approval.consumed` names an
approval with no `approval.recorded` of the same `agenda_id` and `goal_sha256`, and `approval_replay`
when one `approval_id` is consumed more than once or carried by two `executions` rows. One goal may
legitimately consume two different approvals (a rejected attempt, then an approved retry). `reanchor`
applies the same approval checks before it moves the anchor.

Approvals live in their own operator-owned store, `approvals.db` (default `LEQUTIS_STATE/approvals.db`,
override with `LEQUTIS_APPROVALS`), never created by `init`. Only `core/operator_tool.py` writes to it:
    python3 core/operator_tool.py approve <agenda_id> --reason <text> [--hours N] [--longer-reason <text>] [--by <name>]
It refuses a blank reason, a green action ("green action needs no approval"), an unregistered action, a
goal whose stored row no longer matches its sealed hash, and an expiry longer than the default without a
recorded reason. Default expiry: Amber 24 h, Red 1 h; shorter is allowed. Approving a goal that was
`awaiting_approval` returns it to `open`. `status` lists every goal with its risk and whether an approval
is on file. On a single-user host the operator and the worker share one OS principal, so a real approval is
refused as `approval_same_principal`; the gate becomes a real separation only when the approver runs as a
different OS principal (the tests inject one to prove the positive path).

## Memory lifecycle (system 6, v5.7)
`memory` carries `status` (`active | superseded | forgotten`), `superseded_by` and
`content_sha256`. `note <label>:` supersedes the previous active row of the same label only on
acceptance, in the same transaction as the accepted insert (`memory.superseded`); `remember:` of
text already active is a no-op success with one `memory.unchanged`; `log:` always appends. Every
accepted row gets `content_sha256 = sha256(content)` and a `memory.created` event. `verify`
reconstructs each row's status and `superseded_by` from the `memory.*` events and fails
`memory_status_mismatch` or `memory_hash_mismatch` on any disagreement. `recall` and `forget` are
the only actions that read memory content. Details and recorded limits: docs/system6_notes.md.

## Gate trust (system 5, on v5.6, no schema change)
- The kernel never writes the approvals store (read-only handle only); the operator tool refuses a symlinked store path and a world-writable parent.
- Anchor MAC: set `LEQUTIS_ANCHOR_KEY_FILE` to a key file outside the state dir. The anchor carries `mac = HMAC-SHA256(key, canonical({events, tip}))`; `verify` reports `anchor_authenticated` and fails `anchor_mac_mismatch` or `anchor_unauthenticated` (missing mac, or a signed state dir opened without the key). While the key is configured a valid mac is required whatever the identity row says; signing off without the key is honoured only when the chain holds the operator's `anchor.signing` event and the identity row agrees with it.
- `python3 core/lequtis.py anchor-signing off --operator --reason 'why'` is the recorded operator decision that turns signing off (appends `anchor.signing`). While `LEQUTIS_ANCHOR_KEY_FILE` is set it is refused with `key_present`: unset the key (and take it out of service) first, run the command keyless, then verify shows `anchor_authenticated` false.
- `python3 core/lequtis.py reopen <agenda_id> --operator --reason 'why'` moves a parked goal back to open and appends `goal.reopened`; a reopened amber/red goal needs a fresh approval. Attempts are counted from chained events; a lowered count without a chained reopen fails `verify` (`attempts_without_reopen`), and a `goal.reopened` not written by the operator path fails `reopen_not_operator`.
- `tools/pr_gate.py <pr.json>` is a checklist helper, not a lock: exit 0 only for an allowed reviewer (Oracle, Chief of Staff, Alan) at the head sha with green required checks and unmerged; otherwise exit 1 with a reason. See docs/system5_notes.md.
## Nightly review (system 7, no schema change)
`python3 core/lequtis.py review` reads the `events` table, counts event types over the range
after the last `review.closed` up to the tip, lists open items as kinds and ids only
(`awaiting_approval`, `parked`, `anchor_lag`, `approval_expired_unconsumed`), writes a 0600
O_EXCL JSON report to `reviews/<utc-date>.json` in the state dir (a second same-day run writes
`-2.json`, then `-3.json`), then appends `review.closed` {from_seq, to_seq, events,
report_sha256}. The report never carries memory content, task payloads or goal arguments
(DESIGN §5.4a). A review changes no row in `agenda`, `tasks`, `executions` or `memory`.
Scheduling the nightly run is host setup, not kernel code. See docs/system7_notes.md.
## Outbox (system 8b, additive table, revision unchanged)
An external action is an `ACTIONS` entry carrying `"external": True`; it is at least Amber,
and the shipped registry has none. At claim of an approved external goal `run_once` writes
one `outbox` row `pending` (idempotency key = the execution's correlation id, payload = the
sealed args JSON) in the same transaction as `approval.consumed`, and never calls an adapter.
`python3 core/operator_tool.py deliver <outbox_id>` (or `operator_tool.deliver(id)`) is the
only code that calls an adapter registered in `lequtis.OUTBOX_ADAPTERS[action]`. It commits
`attempt_recorded` (attempts + 1) before calling the adapter, then stores the receipt and
appends `outbox.delivered` in one transaction. A second `deliver` of an `attempt_recorded` row
reconciles from the provider's signed ledger (`LEQUTIS_PROVIDER_LEDGER`,
`LEQUTIS_PROVIDER_KEY_FILE`), resends once with the same key only when the ledger clearly has
no entry, and refuses `delivery_in_doubt` when the ledger or key is missing or badly signed.
The transition to `attempt_recorded` (and a resend) is an atomic guarded claim, and a per-row
non-blocking lock (`outbox_locks/` in the state dir) is held across the send, so a concurrent
`deliver` of the same row refuses `already_in_progress` and never calls the adapter twice.
Refusals: `unknown_outbox_row`, `already_delivered`, `already_in_progress`, `no_approval`, `no_adapter`. A row still
`pending` at the next approved external claim or at `review.closed` gets one `outbox.gap` and
is never auto-resent; `review` lists pending rows as `outbox_gap` items. `verify` reads the
provider ledger, never the outbox, and fails `receipt_unconfirmed` when a stored or recorded
receipt is not confirmed by a validly signed ledger entry. No adapter or external action ships.
See docs/system8b_notes.md (DESIGN §5.5, §5.5a).
## Run it

    python3 -m unittest discover -s tests -v          # 183 tests, from the repository root
    export LEQUTIS_STATE="$HOME/lequtis-demo"
    python3 core/lequtis.py init
    python3 core/lequtis.py goal "remember: the sky is blue"
    python3 core/lequtis.py run-once                  # exit 0 on succeeded/idle, 1 on failed
    python3 core/lequtis.py status
    python3 core/lequtis.py verify
    python3 core/lequtis.py review                    # nightly review: report + review.closed
    python3 core/lequtis.py reanchor --operator --reason 'why'   # heal anchor lag; operator decision recorded
    python3 core/lequtis.py recover                  # close runs whose worker died
    python3 core/operator_tool.py deliver <outbox_id>  # send one pending external outbox row (needs a registered adapter)

Environment: `LEQUTIS_STATE` (default `~/.lequtis`); SQLite database `lequtis.db`,
artifacts in `artifacts/`. Schema revision `lequtis-os-kernel-5.7`. A `lequtis-os-kernel-5.6`
state directory is migrated on `init` by a recorded additive migration: `memory.status`,
`memory.superseded_by` and `memory.content_sha256` are added, existing rows are backfilled
`active` with the hash of their stored content, a chained `schema.migrated` (`kind: additive`)
event is appended and the revision is updated (only after `verify` reproduces the existing
anchor). A `lequtis-os-kernel-5.5`
state directory is migrated on `init` by a recorded additive migration: columns `agenda.risk`,
`agenda.action`, `agenda.goal_sha256`, `executions.worker_principal` and `executions.approval_id` are added, existing goals are
backfilled from their titles using the current registry risk (unknown verbs become Amber), a chained
`schema.migrated` (`kind: additive`) event is appended and the revision is updated. A
`lequtis-os-kernel-5.4` state directory is migrated by a recorded no-op (identical shape to 5.5) and
then the 5.5 → 5.6 and 5.6 → 5.7 additive steps. Every migration runs only after `verify` reproduces the existing anchor: a
truncated, edited or re-anchored chain is refused by the migration and left untouched for the operator
(`reanchor --operator`). Any other mismatched revision is refused by the guard, and so is a database
labelled `lequtis-os-kernel-5.6` whose shape is not the 5.6 schema, or `5.7` whose shape is not
the 5.7 schema.

`status` on a state directory that does not exist creates nothing. Python 3 stdlib only.

## What is deliberately not here yet (the systems to add)

| System | What it adds | State |
|---|---|---|
| Senses / actions | action registry; `remember:`, `note <label>:`, `recall:`; external verbs refused before any act (v5.5) | built (Kimi K3) |
| Memory lifecycle | `log:` episodic, `note:` supersede, `remember:` idempotent, `forget:` red; status and content hash reconstructed by verify; 5.6 → 5.7 additive migration (v5.7, DESIGN §5.2) | built (system 6, awaiting Q review) |
| Approval gate | risk declared per action; Amber/Red needs a recorded approval from a different principal; operator-owned approvals store; expiry; one-time consumption (v5.6, DESIGN.md §4) | built (Kimi K3); follow-up delivered, awaiting Q review and Alan's GO |
| Gate trust fixes | fail-closed PR gate, reviewer-author check, anchor MAC, operator reopen | built (system 5, on v5.6; see docs/system5_notes.md) |
| Recovery | single-transaction state+events, anchor lag vs tamper, operator-gated re-anchor, pid-start liveness, attempt cap over crashes/rejections/errors (v5.4.2) | built |
| Backup / restore | `backup --to <dir>`, `restore --from <dir> --to <newdir>`; SQLite online backup API, anchor copied byte for byte, manifest with hashes, copy verified against its own anchor before success; neither appends an event; see docs/system8a_notes.md (DESIGN §5.3, §5.3a) | built (system 8a, awaiting Q review) |
| Review | `review`: counts events over the range after the last `review.closed`, lists open items (ids and kinds only), writes `reviews/<utc-date>.json` 0600 O_EXCL, appends `review.closed`; no schema change; see docs/system7_notes.md (DESIGN §5.4, §5.4a) | built (system 7, awaiting Q review) |
| Outbox | external actions at least Amber, none shipped; claim writes a `pending` outbox row and never sends; `operator_tool.py deliver <outbox_id>` sends once via a registered adapter with `attempt_recorded` first, ledger reconciliation, one resend, `delivery_in_doubt`; gaps at next external claim or `review.closed`; `verify` confirms receipts against the provider's signed ledger; see docs/system8b_notes.md (DESIGN §5.5, §5.5a) | built (system 8b, awaiting Q review) |

v5.6 adds the approval gate and the additive schema migration; see docs/system4_notes.md. v5.4 also checks worker pid start time against pid reuse. v5.4.2 counts every failed attempt (crashed, rejected, unsupported, error) and parks a goal after 3, and `init` refuses to relabel a mismatched schema revision. v5.5 adds the action registry, two new actions and one read-only sense; each criterion is deterministic and computed by the separate verifier.

## Threat model

See THREAT_MODEL.md. In one line: it defends against a faulty or careless worker and partial tampering, not against a principal who can rewrite the whole state directory. The anchor belongs on a host the worker cannot write in production.

Evidence label on every result: `LOCAL PROOF, NOT LIVE VPS VERIFIED`.
