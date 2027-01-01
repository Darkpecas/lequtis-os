# System 7 notes: nightly review (DESIGN.md §5.4, §5.4a; frozen R1–R5)
Written by Kimi K3, 28 Dec 2026. Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.
## What was built
One command on the kernel CLI (`core/lequtis.py review`), printing one JSON object on stdout and
exiting 0. It is the nightly self-review: it reads `events` and the metadata tables, writes a JSON
report under `reviews/` in the state directory, and appends one `review.closed` event. The
command is the deliverable; scheduling it (cron or a systemd timer) is host setup, not kernel
code. There is no schema change: schema revision stays `lequtis-os-kernel-5.7` and no table is
added.
## What one review does
1. `init()`; read every `events` row (`seq`, type, payload and hash columns) in seq order.
2. `to_seq` = the tip seq (0 on a fresh state). `from_seq` = the seq of the last `review.closed`
   event, or 0 when there is none. `events` = `to_seq` minus `from_seq`.
3. `counts` = event type -> count over the half-open range `(from_seq, to_seq]`: seq strictly
   greater than `from_seq` up to and including `to_seq`. The `review.closed` appended by this
   run is not in its own range; the next review starts at it. Keys with a count of zero are
   omitted.
4. `items` = open items, each a kind and ids only (DESIGN §5.4a):
   - `awaiting_approval` — agenda row in status awaiting_approval: {kind, agenda_id}.
   - `parked` — agenda row in status parked: {kind, agenda_id}.
   - `approval_expired_unconsumed` — a chained `approval.recorded` approval not consumed (no
     execution row carries its id and no `approval.consumed` event names it) whose `expires` is
     at or before the review time: {kind, approval_id, agenda_id}.
   - `anchor_lag` — an anchor file is present and the anchor relation is `anchor_behind`:
     {kind, anchor_events, events}.
5. The report object is {schema, generated, from_seq, to_seq, events, counts, items}. It is
   written as sorted, indented JSON with a trailing newline to `reviews/<utc-date>.json`
   (mode 0600, O_CREAT|O_EXCL|O_NOFOLLOW, fsynced, directory fsynced). The `reviews` directory
   is created if needed and set to 0700. A second run on the same UTC date writes
   `reviews/<utc-date>-2.json`, then `-3.json`, and so on; an existing report is never
   overwritten or touched.
6. `review.closed` is appended with exactly {from_seq, to_seq, events, report_sha256}, where
   `report_sha256` is the sha256 of the report file bytes. The anchor is synced before the
   commit (r2, S7-3), inside the same write transaction.
7. stdout carries the report object plus three fields: `report` (the file path), `report_sha256`
   and `review_closed_seq`.
## Privacy rule (DESIGN §5.4a)
The report carries counts, event types and ids only. It never carries memory content, never a
task payload and never a goal argument or title. Only `recall` may read memory content (M9);
the review reads event type and payload ids, `agenda.status` and approval metadata.
## Read-only guarantees
A review writes nothing to `agenda`, `tasks`, `executions`, `memory`, `memory_staging`,
`verifier_observations` or `identity`. The only rows it adds are the report file and one
`review.closed` event (and, once the outbox exists, an `outbox.gap` where the outbox rules say
one is due). A review never changes an anchor relation other than syncing the anchor to the
chain it just extended.
## Anchor signing (FINDING S7-2, r2 correction)
Syncing the anchor keeps a signed anchor signed only when `LEQUTIS_ANCHOR_KEY_FILE` is present
in the review's environment. A keyless write to a state directory that already holds a signed
anchor rewrites `anchor.json` without its `mac` (the same pre-existing kernel `_write_anchor`
behaviour as a plain `goal`), and `verify` then reports `anchor_unauthenticated` until the next
write that carries the key re-signs it. The nightly timer MUST therefore run with
`LEQUTIS_ANCHOR_KEY_FILE` set. Failing closed on a keyless write to a signed state is recorded
as a known gap for a later ruling, not changed here.
## Concurrency (FINDING S7-3, r2 fix)
`_review` takes the SQLite write lock (`BEGIN IMMEDIATE`) before it reads `events`, and reads
the last `review.closed` seq and the tip only inside that lock; the report file, its sha256 and
the `review.closed` row all come from that one locked read. The anchor sync is done before COMMIT,
on the locked connection (`_write_anchor(..., db=db)`), so the anchor written is the one for
this range and no other writer can move the tip between the read and the sync; a fault in the
anchor write rolls the review transaction back. A review that was waiting on the lock therefore starts its range at the previous
review's marker (events 0 if nothing else was appended) and never overlaps it. Probe result:
8 parallel reviews on one state gave exactly one non-zero range and seven zero-event rows,
with contiguous, non-overlapping ranges and `verify` ok (see the r2 delivery message for the
exact output).
## Errors
An unexpected fault is returned as {"ok": false, "reason": "error", "error": "<ExceptionName>"}
with exit 1 and no traceback on the terminal. A normal review exits 0.
## Frozen tests
`tests/test_system7_frozen.py`, sha256 8b2c53138a2dc6bb326970c9cbd6e37104802e18d9816e8aa2939bded55d9540
(Q's file at FINDING S7-1b, on Q's tip cd63c75 / remote b4d480d; the first file aa06007e had two
defects in R3 only, amended at 2003baa8 by FINDING S7-1, and its R3 docstring convention was
corrected to `previous to_seq + 1` at 8b2c5313 by FINDING S7-1b; DESIGN §5.4a records the ruling).
The file was run red on the system 8a r2 tip before the implementation commit: Ran 5 tests,
FAILED (failures=5), R1–R4 exit 2 usage (no review command), R5 nested run red, no Traceback.
After the build: R1–R5 green (R5 runs the full suite from the delivered tree and the G12-style
clean scan). The frozen file was not edited by the builder.
## Recorded limits
- A report file is written before `review.closed` is appended. If the process dies between the
  two, the report exists but no marker was recorded; the next run writes `-2.json` and covers
  the same range again. Nothing is lost and nothing is double-counted in the chain.
- The anchor lag item is a report of `anchor_behind` at review time; the review then syncs the
  anchor, so a later review will not list it again.
- `review` reads the whole events table; on a very large state the report is still bounded by
  event types and open items, not by event count.
