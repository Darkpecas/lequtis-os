# System 8a notes: backup and restore (DESIGN.md §5.3, §5.3a; frozen S1–S5)

Written by Kimi K3, 28 Dec 2026. Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.

## What was built

Two commands on the kernel CLI (`core/lequtis.py`), both printing one JSON object on stdout:

- `backup --to <dir>` — copies the live state (named by `LEQUTIS_STATE`) into a new or empty
  directory outside the state directory: `lequtis.db`, `anchor.json`, `manifest.json`.
- `restore --from <dir> --to <newdir>` — restores a verified backup into a new state directory and
  verifies it there. It never reads or writes the live state directory.

Exit 0 with `{"ok": true, ...}` on success; exit 1 with `{"ok": false, "reason": "<token>", ...}`
on refusal; exit 2 with a usage line for malformed arguments. No traceback reaches the terminal:
unexpected faults come back as `{"ok": false, "reason": "error", "error": "<ExceptionName>"}`.

Neither command appends an event to the live chain.

## backup

1. Destination must resolve outside the state directory (`dest_inside_state`) and be absent or an
   empty directory (`dest_not_empty`). A destination inside the state directory is refused before
   anything is created; nothing is left behind in the state directory.
2. The database is copied with SQLite's online backup API into a temp file in the destination
   directory, switched to journal mode DELETE so the copy is one self-contained file, and fsynced.
   No `-wal` or `-shm` file is copied. `db_sha256` is the sha256 of that file's bytes.
3. `anchor.json` is copied byte for byte, so a signed anchor keeps its `mac`.
4. The copy is opened read-only and verified against its own anchor by the same rule as live
   `verify` (see "Shared verify rule" below) before success is reported.
5. `manifest.json` = {schema, events, tip, anchor_sha256, db_sha256, created}. `events` and `tip`
   are the verified copy's; `anchor_sha256` and `db_sha256` are the file bytes as copied.
6. The whole directory is re-checked with the same routine restore uses. If any step fails, the
   files this run wrote are removed (and the directory, if this run created it) and the refusal is
   returned.

## restore

1. Destination must resolve outside the state directory (`dest_inside_state`) and be absent or an
   empty directory (`dest_not_empty`). Existing contents are never touched.
2. The backup directory is validated completely before a byte is written: manifest present and
   well formed (`manifest_mismatch`), both file hashes equal the manifest (`manifest_mismatch`),
   the anchor parses (`anchor_mismatch`), the database verifies against that anchor by the shared
   rule (the verify reason is passed through, e.g. `hash_mismatch`, `anchor_mismatch`,
   `anchor_mac_mismatch`), and the verified events and tip equal the manifest's
   (`manifest_mismatch`).
3. The three files are written to the destination, fsynced, and the destination is validated
   again; on any failure the files written are removed and the refusal is returned.

## Shared verify rule

`verify_chain` and the snapshot check both call `_verify_parts` (chain hash, approval, reopen,
attempts and memory checks, then anchor authentication and anchor relation), so a backup is
verified by exactly the live rule. `_anchor_auth` is the same rule factored through
`_anchor_auth_with(anchor, rows, key_configured, key, state)`; for a snapshot the signing inputs
are the environment key (if `LEQUTIS_ANCHOR_KEY_FILE` is set) and the snapshot database's own
`anchor_signing` identity row, never the live state directory's.

A snapshot is read through a read-only SQLite URI (`mode=ro`), so checking a backup never creates
a journal, `-wal` or `-shm` file beside it.

## Signed and unsigned: what the manifest does and does not defend (§5.3a)

Without a signing key the manifest and anchor sit beside the database in the same backup
directory. An adversary who can rewrite all three together (database, anchor and manifest) can
produce a backup that passes restore if the anchor is naive: the manifest hashes only bind the
files to each other, and an unsigned anchor only binds the chain to itself. The real defence is
the signed anchor from system 5 with the key held outside the state directory and outside the
backup: an attacker without the key cannot forge the `mac` for a rewritten chain, and
`anchor_mac_mismatch` or `anchor_unauthenticated` refuses the restore. Keep the key off the
backup medium.

A signed backup restored without the key is refused `anchor_unauthenticated` at restore, and
nothing is written: restore never writes a state dir it cannot vouch for. Restoring a signed
backup with a different key is refused `anchor_mac_mismatch`. Taking a backup of a signed state
also needs `LEQUTIS_ANCHOR_KEY_FILE` set to the right key in the operator's environment: the copy
is verified against its anchor by the live rule, so a backup run without the key is refused
`anchor_unauthenticated` (fail closed; the operator needs the key present for both directions).
Signing turned off by the recorded operator decision (`anchor-signing off`) is honoured in a
snapshot only when the snapshot's own chain holds that `anchor.signing` event and its identity
row agrees, exactly as live verify does; a signed backup with its mac stripped and its identity
row edited to `off` is refused `anchor_unauthenticated` with or without the key.

## Known limits

- `approvals.db` and `artifacts/` are not part of the backup: the backup holds the kernel
  database, the anchor and the manifest only. Approvals are operator-owned and separate by
  design; an approval consumed before the backup is recorded in the chain, and the operator store
  is not copied.
- The kernel never uploads. Copying a backup directory off-host is the operator's job.
- The manifest is not signed; its integrity comes from the anchor and, above all, the signed
  anchor with an off-host key.
- A backup taken while another process is mid-transaction is consistent to the last committed
  transaction (SQLite online backup semantics), and the anchor it copies may then lag the
  database by those events; backup verifies the copy against the copied anchor and would refuse
  `anchor_behind` in that case rather than report a good backup. Take backups when the queue is
  quiet.
- Restore refuses a destination inside the live state directory; restoring over live state is a
  deliberate operator action outside this command (stop the worker, move the directory aside).

## Tests

- `tests/test_system8a_frozen.py` (Q's frozen S1–S5, DESIGN at d1080e3, section sha256
  877cacb9…): 6 tests, red on c3eef29 before this implementation, green after.
- `tests/test_system8a_extra.py` (non-frozen, Q's ruling on Oracle's five coverage gaps):
  refused restore leaves nothing behind and the source backup byte-identical; wrong-key restore
  refused `anchor_mac_mismatch`, no-key restore refused `anchor_unauthenticated`, backup of a
  signed state without the key refused `anchor_unauthenticated`; spliced backup (db from one
  backup, anchor from another) refused `anchor_mismatch` / `anchor_behind`; missing or broken
  inputs (no source dir, no database, truncated database, garbage manifest, non-existent state)
  give clean JSON exit 1 with no traceback; backup leaves the live anchor.json and state dir
  listing unchanged and the copy is a single file in journal mode delete; a signed backup with
  the mac stripped and the identity row set to `off` is refused `anchor_unauthenticated` with
  and without the key.
- 151 tests in total, green locally (fresh-clone receipt in the delivery message).
