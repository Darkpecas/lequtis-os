# System 8b notes: the outbox (DESIGN.md §5.5, §5.5a; frozen O1–O6 and O7)
Written by Kimi K3, 28 Dec 2026. Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.
## What was built
- An `outbox` table (additive, same schema revision `lequtis-os-kernel-5.7`):
  `outbox(id, agenda_id, goal_sha256, action, payload, idempotency_key, state, attempts,
  created, delivered_at, receipt)`. `state` is one of `pending`, `attempt_recorded`, `delivered`.
- `lequtis.OUTBOX_ADAPTERS`: an empty dict. A host registers an adapter callable per action
  name; no external action and no adapter ships in the tree.
- `action_risk()`: an action whose registry entry carries `"external": True` is at least
  `amber`, whatever its declared risk. The shipped registry has no external action.
- `operator_tool.deliver(outbox_id)` and the CLI `python3 core/operator_tool.py deliver <outbox_id>`:
  the only code that calls an adapter. It prints one JSON object and exits 0 when `ok`, 1 otherwise.
- `verify` (and the snapshot check used by `backup`/`restore`) now also reads the provider's
  signed ledger and confirms every recorded delivery receipt against it.
- `review` lists outbox rows still `pending` or `attempt_recorded` as `outbox_gap` items and
  appends one `outbox.gap` per due row before `review.closed` (S8b-2 ruling, r2).
## What happens at claim
When `run_once` claims an approved goal whose action is external (registry entry `"external": True`),
inside the same transaction that consumes the approval it:
1. appends one `outbox.gap` for every other outbox row still `pending` (a later approved
   external claim is one of the two gap triggers; the row is not auto-resent);
2. inserts one `outbox` row `pending`, `attempts` 0, `idempotency_key` = the execution's
   correlation id, `payload` = the sealed canonical args JSON, `goal_sha256` = the goal binding.
`run_once` never calls an adapter. The execution returns with `outbox_id` set and `delivered`
false; the goal is not reported delivered. No other event is added at claim: the row itself is
the record, and `approval.consumed` and `execution.started` are the chained evidence.
## Delivery protocol (§5.5a, at-most-once with a recorded gap)
`deliver(outbox_id)` refusals, checked in this order: `unknown_outbox_row`; `already_delivered`;
`no_approval` (no execution row carries an approval id that is both recorded and consumed in
the chained events for this row's `agenda_id` and `goal_sha256`); `no_adapter` (nothing callable
registered for the row's action).
- Row `pending`: the transition to `attempt_recorded` is an atomic claim (FINDING S8b-1, r2):
  `BEGIN IMMEDIATE; UPDATE outbox SET state='attempt_recorded', attempts=attempts+1 WHERE id=?
  AND state='pending'; COMMIT`; only a caller whose guarded UPDATE changed exactly one row
  (rowcount 1) calls `adapter(idempotency_key, payload)` once. Any other caller that loses the
  claim does not call the adapter: it returns `{ok: false, reason: already_in_progress}` while
  the row is `attempt_recorded`, or `already_delivered` once the winner has finished. On a
  receipt `{receipt_id, idempotency_key, ts}` with
  the same key, one transaction stores `state='delivered'`, `delivered_at`, `receipt` (canonical
  JSON of the receipt) and appends `outbox.delivered` {outbox_id, agenda_id, idempotency_key,
  receipt}; then the anchor is synced. Returns `{ok: true, outbox_id, idempotency_key, receipt}`.
- Adapter raises (or returns something that is not a matching receipt): `{ok: false, reason:
  adapter_failed}` (or `adapter_bad_receipt`), the row stays `attempt_recorded`.
- Row `attempt_recorded` (a previous delivery attempt did not record its outcome): read the
  provider ledger from `LEQUTIS_PROVIDER_LEDGER` and `LEQUTIS_PROVIDER_KEY_FILE`, never from the
  outbox.
  - ledger or key env missing, file unreadable, malformed line, or any signature invalid →
    `{ok: false, reason: delivery_in_doubt}`; nothing is called; retry later.
  - a validly signed entry for this `idempotency_key` → reconcile without calling the adapter:
    store the receipt from the entry, mark delivered, append one `outbox.delivered`, sync the
    anchor, return `{ok: true, reconciled: true, ...}`. If the entry's `payload_sha256` does not
    match the stored payload, refuse `delivery_in_doubt`.
  - the ledger is valid and clearly has no entry for the key → nothing was sent: resend once
    with the same key (`attempts` becomes 2). The resend is the same kind of atomic claim,
    guarded on the attempt count that was read (`WHERE id=? AND state='attempt_recorded' AND
    attempts=?`); a caller that loses that claim returns `already_in_progress` and does not
    call the adapter. On success the outcome is recorded as above with `{ok: true}` and no
    `reconciled` flag.
- `verify` never writes. It requires, for every outbox row in state `delivered`, that the row
  carries a receipt confirmed by the ledger, and for every `outbox.delivered` event that its
  receipt matches a validly signed ledger entry with the same `receipt_id` and
  `idempotency_key`; otherwise `receipt_unconfirmed` with the `outbox_id`. Missing or untrusted
  ledger environment with a delivered row is `receipt_unconfirmed`, so a verifier who cannot
  reach provider truth fails closed rather than passing.
### Per-row send lock (FINDING S8b-1, second half)
The guarded claim alone is not enough. While the winner is inside the adapter call the row is
already `attempt_recorded` and the provider ledger is still empty, so a second `deliver` starting
in that window would pass the ledger check, win the resend claim and call the adapter again
(Oracle's staggered race, 0.3–0.45 s behind a 0.6 s adapter). So `deliver`, after the refusal
checks and before re-reading the row, takes a per-row non-blocking exclusive file lock:
`fcntl.flock(LOCK_EX | LOCK_NB)` on `outbox_locks/<first 32 hex of sha256(outbox_id)>.lock`
inside the state dir (directory 0700, file 0600, `O_NOFOLLOW`), held for the whole send. A
concurrent `deliver` on the same row that cannot take the lock returns `{ok: false, reason:
already_in_progress}` immediately and never calls the adapter; a caller that gets the lock
re-reads the row under it and finds `delivered` (`already_delivered`) if the previous holder
finished. The OS releases the lock if the holder dies, so a crashed sender does not wedge the
row; the `attempt_recorded` row and the provider ledger remain the durable record, not the lock.
The lock is per row and advisory: it serialises cooperating `operator_tool.deliver` processes,
not an arbitrary process that writes the state directory directly. The lock directory is
runtime state only: it is not an event, not a schema change and not part of the backup
(`backup` copies only `lequtis.db`, `anchor.json` and `manifest.json`), so a restore starts
with no lock files and the next `deliver` recreates them. The static clean-tree scan reads
delivered files only and never sees a state directory. Probe (r2): four
simultaneous processes (Q's X1) and two staggered by 0.35 s behind a 0.6 s adapter each give one
adapter call, `attempts` 1, one `outbox.delivered`, `verify` ok, loser `already_in_progress`.
## Provider ledger format (the test provider's; the host's provider may differ)
One JSON object per line: `{idempotency_key, payload_sha256, receipt_id, ts, sig}`. `sig` is
HMAC-SHA256 hex under the key file's bytes (trailing whitespace stripped) over the canonical
JSON of the entry without `sig`. `payload_sha256` is the sha256 hex of the payload string as
stored in the row. The test provider deduplicates on `idempotency_key` and returns its recorded
receipt on a repeat call. The outbox never writes the ledger. The adapter signature is
`adapter(idempotency_key, payload)`; real adapters must be idempotent on `idempotency_key`.
## Gaps and review
A `pending` row gets exactly one `outbox.gap` {outbox_id, agenda_id, idempotency_key}: at the
next approved external claim, or when `review.closed` is appended, whichever comes first. A
pending row merely waiting for the operator is not a gap until then; `verify` writes nothing.
`review` lists every row still `pending` or `attempt_recorded` at review time as an item
`{kind: outbox_gap, outbox_id, agenda_id, idempotency_key}` — a row gapped at an earlier claim
or review stays listed while it remains undelivered (S8b-2 ruling, r2) — and its `gaps` field (when non-empty) names the rows gapped by that run. The gap
event is appended before `review.closed` in the same transaction: an `outbox.gap` raised by
review sits after the report's `to_seq` and before `review.closed`, so it is recorded in the
chain and covered by the next review's range, which starts at that `review.closed` seq. Rows
are never auto-resent.
## Rows left attempt_recorded (FINDING S8b-2, r2 ruling)
A row left `attempt_recorded` by a failed send (`adapter_failed`, `adapter_bad_receipt`) or by
a crash is surfaced by `review`: the review lists every outbox row in state `pending` OR
`attempt_recorded` as an `outbox_gap` item `{outbox_id, agenda_id, idempotency_key}`, and
appends one `outbox.gap` event (same payload shape) for each such row that does not already
have one, before `review.closed` and inside the same locked transaction (r2, S7-3). An
`attempt_recorded` row is gapped by review only, never at an approved external claim (at a
claim only `pending` rows are gapped, frozen O3). The item stays listed on every review until
the row is delivered or reconciled from the ledger, when it clears. `review` itself never
calls an adapter and never changes the row.
## Disclosed conventions
- The 8b test file's docstring lists the conventions: test action name `external:`, the fake
  provider's ledger and key files placed outside the state dir, `deliver` called in process and
  via its JSON output, the receipt column holding canonical JSON, and the review item shape.
- Frozen O3 says a gap raised at the next claim is listed by a later review; the review
  therefore lists every pending row, not only rows becoming a gap in that run.
- The r2 ruling for S8b-2: review lists pending AND attempt_recorded rows as `outbox_gap`
  and appends one `outbox.gap` per such row without one; attempt_recorded is gapped by review
  only, not at claim; the item clears once the row is delivered or reconciled.
- `init()` tolerates a `5.7` state directory whose only missing table is `outbox` (a pre-8b
  5.7 database): it is accepted as the 5.7 shape and the outbox is created on demand by the
  existing create-if-absent DDL. The revision is not bumped.
- A pre-8b `5.7` directory with any other shape difference is still refused by the guard.
## Limits
- At-most-once is real only because the attempt marker is committed before the adapter is
  called and the per-row lock is held across the call; a host that registers an adapter which is
  not idempotent on the key can still cause a provider-side duplicate on the single resend
  after a genuine crash (the lock is gone with the process, the row stays `attempt_recorded`).
- The outbox trusts the provider's ledger as provider truth; a forged ledger signed with a
  leaked provider key defeats confirmation. No adapter or external action is shipped.
- Verification is local proof only; nothing here has run on the live VPS.
