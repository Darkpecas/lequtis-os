# LeQutis v5 threat model (one paragraph)

The adversary the v5 skeleton defends against is a **faulty or careless worker and a partial tamperer**, not a principal who controls the state directory. A worker process may crash, write the wrong artifact, report its own success, or try to edit the rows it wrote; the verifier runs in a separate process, checks the criterion sealed at claim time against the chained `criterion.sealed` event, reads only the artifact and the staged memory row, and its verdict must match its own `verifier_observations` row. The hash chain plus `anchor.json` detect edits to any event and truncation of the tail. What it does **not** defend against: a principal with write access to the whole state directory can rewrite memory, task payloads, criterion hashes, every event hash and the anchor in one pass, and `verify` will report ok; the anchor only catches partial tampering. The anchor therefore belongs, in production, somewhere the worker cannot write (a separate host, an append-only store, or a signed checkpoint held by a different key holder); until then the evidence label stays "LOCAL PROOF". `reanchor` only moves the anchor forward along a chain that is internally valid and strictly extends the current anchor, and only with a recorded operator decision (`--operator`, logged as an `anchor.reanchored` event), because events appended after the anchor are not yet authenticated: a rewrite of the anchored prefix cannot be blessed by re-anchoring, but a DB-only writer who appends forged events after it can, until the anchor lives off-host or events are signed. The operator flag is only as trustworthy as who can run the CLI: anyone who can run it as the operator can pass `--operator` to reanchor, or kill a worker three times to park a goal; that is the boundary of this model, not a defect in the cap. A goal that fails verification `MAX_ATTEMPTS` (3) times in any way (crashed, rejected, unsupported, error) is parked rather than retried, so a persistently failing action cannot spin in a hot loop.

System 3 (v5.5) refuses external verbs at parse time before any act; that is a fail-closed
refusal list, not a classifier, and it only ever refuses. System 4 (approval gate) is a
procedural control against accidents and haste, not a security boundary, until the approver
runs as a different OS principal from the worker; on a single-user host nothing separates
the two cryptographically.
The v5.6 approval gate adds a boundary: approvals are written only by `core/operator_tool.py` into a
separate store (`approvals.db`, mode 0600, never created by `init`), and an Amber or Red goal is not
claimed without a valid approval bound to its sealed `goal_sha256`, unexpired, unconsumed and from a
different OS principal than the worker's. It is a procedural control against accidents and haste, not
a security boundary on a single-user host: the operator CLI and the worker share one OS principal, so
a real approval is refused as `approval_same_principal` and the positive path is proven only with an
injected principal in tests. The store is readable by anyone who can read the state directory; its
protection is that only the operator tool writes it and the kernel consumes an approval once.

The v5.6 follow-up closes two gaps the Oracle and CoS found in the first cut: the kernel no longer
trusts the approvals store on its own. An approval row counts only if its id appears in a chained
`approval.recorded` event matching its goal hash, agenda and approver, and consumption is recorded in
the main database (`executions.approval_id` plus `approval.consumed`), never by writing to the store.
`verify` rejects a consumption that is unrecorded or repeated (keyed on `approval_id`, so a goal may
consume a second, fresh approval after a rejected attempt), and `reanchor` refuses to move the anchor
past such a chain. A row typed straight into the store is refused as `approval_unrecorded`; resetting a
store column cannot make an approval reusable. The
residual limit is the chain itself: a writer who can rewrite the whole state directory and the anchor
can still forge history, as the first paragraph says.

System 5 additions: the approvals store stays read-only to the kernel; the anchor can be signed with an operator-held HMAC key outside the state directory (verify reports anchor_authenticated, and a signed state dir opened without the key is refused anchor_unauthenticated until the operator records anchor-signing off). While the key is configured the key is the authority: the anchor is always signed, a valid mac is required whatever the identity row says, and `anchor-signing off` is refused `key_present` — the operator turns signing off by unsetting the key first and running the command keyless. tools/pr_gate.py is a checklist helper, not a lock: all agents push through one GitHub account, so the real control on main is branch protection plus Alan's GO GATE.

System 6 (v5.7) memory lifecycle: `verify` reconstructs each memory row's status, `superseded_by`
and content hash from the `memory.*` events in the chain, so a direct SQL edit of a row's status
fails `memory_status_mismatch` and a row whose content or hash disagrees fails
`memory_hash_mismatch`. `forget:` is red, needs a distinct-principal approval, and blanks the
memory row (content `''`, hash kept, `PRAGMA secure_delete = ON`, WAL checkpoint); it is logical
erasure of the memory row, not redaction of history: the immutable chain is not rewritten and
the same text can remain in `agenda.title`, `goal.created`, `tasks` and other events that quoted
it, and old bytes can survive in backups or on storage media. Migration trust boundary: rows
that predate 5.7 and have no `memory.created` event are accepted as backfilled active rows, so
`verify` cannot tell a backfilled row from one hand-inserted into the old database before
migration. Only `recall` and `forget`'s own match read memory content; any future action that
reads memory is amber at least.

System 8a (backup and restore): `backup --to <dir>` copies the database with SQLite's online backup
API into a new or empty directory outside the state dir, copies `anchor.json` byte for byte, writes
`manifest.json` (events, tip, anchor_sha256, db_sha256, created) and verifies the copy against its
own anchor by the live verify rule before reporting success; `restore --from <dir> --to <newdir>`
validates the backup fully before writing, restores into a new directory and verifies it there. A
tampered event fails the chain check (`hash_mismatch`) or the anchor relation (`anchor_mismatch`);
a manifest edited in any field, or a missing manifest, fails `manifest_mismatch`. The manifest is
not signed: without a signing key an adversary who rewrites database, anchor and manifest together
can forge a backup, so the real defence is the system 5 signed anchor with its key held outside the
state dir and off the backup medium. Neither command appends an event to the live chain. See
docs/system8a_notes.md.

System 7 (nightly review): `review` is read-only over the state tables. It reads `events` and
metadata only and its report carries event counts, event types and ids, never memory content,
task payloads or goal arguments (DESIGN §5.4a); only `recall` may read memory content. The
report is written 0600 O_EXCL and its sha256 is recorded in the chained `review.closed` event,
so a report edited afterwards no longer matches the chain. A review is not a tamper detector on
its own: it reports what the chain and the tables say at review time, and a principal who can
rewrite the whole state directory can rewrite both (see the first paragraph). A lagging anchor
is listed as an `anchor_lag` item before the review appends its own event and syncs the anchor
to the new tip.
System 8b (outbox): an approved external action is never sent by `run_once`. The claim writes one
`pending` outbox row in the same transaction as `approval.consumed`, and only the operator-run
`operator_tool.py deliver <outbox_id>` calls a registered adapter, once per attempt. Delivery is
at-most-once with a recorded gap: the row is committed `attempt_recorded` before the adapter is
called, so a crash after the provider accepted leaves a marker, not a silent retry; a per-row
non-blocking lock held across the send makes a concurrent second `deliver` refuse
`already_in_progress` instead of sending again. A second
`deliver` trusts only the provider's signed ledger, outside the state dir: an entry reconciles,
no entry means one resend with the same idempotency key, and a missing, unreadable or badly
signed ledger is `delivery_in_doubt` with nothing called. A row left `pending` when the next
approved external goal is claimed or when `review.closed` is appended gets one `outbox.gap` and
is never auto-resent. `verify` confirms every delivered receipt against the ledger and never
against the outbox, so a receipt forged in the database or the chain is `receipt_unconfirmed`;
an adversary who can forge the provider's signature, or who holds the provider key, is outside
this boundary. Adapters must be idempotent on the key. No external action and no adapter ship.
