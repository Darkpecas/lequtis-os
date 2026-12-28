# LeQutis v5.5.2 — skeleton with senses and actions

Built like a human: skeleton first, then systems added one at a time.
This is the skeleton only. Each later system plugs into it without changing the spine.

## The spine (one path, one chain)

    GOAL -> TASK -> EXECUTION -> STATE -> AUDIT

`run_once()` is the only way work happens:

1. **Goal** — claims the oldest `open` row in `agenda`.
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
   (`goal.created`, `goal.claimed`, `task.created`, `execution.started`, `execution.acted`,
   `execution.verified`, `state.updated`, `audit.closed`, or `execution.failed`), plus `criterion.sealed` at claim time.
   The chain tip is also anchored in `anchor.json` outside the database, so truncation fails `verify`.

## Supported actions (system 3, v5.5)

- `remember: <text>` — writes one memory row (kind `semantic`), verified by `memory_equals`.
- `note <label>: <text>` — writes a labelled note (kind `note:<label>`), verified by `note_equals`
  (kind, label and text are all sealed at claim time).
- `recall: <text>` — a read-only sense over persisted memory: no staging row, verified by
  `memory_present`; fails closed (`memory_absent`) when nothing matches.
- External verbs (`send`, `email`, `buy`, `order`, `pay`, `call`, `post`, `delete`, `publish`,
  `upload`, `transfer`, `book`, `subscribe`, `deploy`, `run`, ...) are refused by parse before
  any act: goal `parked`, no staging, no artifact, `execution.failed` carries
  `refused: external_side_effect` and the verb. They stay refused until the approval gate exists.
- Anything else fails closed and is **parked**: task `failed`, execution `failed`, goal `parked`,
  no memory row, and the next open goal runs (no head-of-line blocking).

## Run it

    cd /workspace/lequtis_v5
    python3 -m unittest discover -s tests -v          # 42 tests
    export LEQUTIS_STATE=/tmp/lequtis-demo
    python3 core/lequtis.py init
    python3 core/lequtis.py goal "remember: the sky is blue"
    python3 core/lequtis.py run-once                  # exit 0 on succeeded/idle, 1 on failed
    python3 core/lequtis.py status
    python3 core/lequtis.py verify
    python3 core/lequtis.py reanchor --operator --reason 'why'   # heal anchor lag; operator decision recorded
    python3 core/lequtis.py recover                  # close runs whose worker died

Environment: `LEQUTIS_STATE` (default `~/.lequtis`); SQLite database `lequtis.db`,
artifacts in `artifacts/`. Schema revision `lequtis-os-kernel-5.5`. A `lequtis-os-kernel-5.4`
state directory is migrated on `init` by a recorded no-op (the schema shape is identical): a
chained `schema.migrated` event is appended and the revision string is updated, but only after
`verify` reproduces the existing anchor: a truncated, edited or re-anchored chain is refused by
the migration and left untouched for the operator (`reanchor --operator`). Any other
mismatched revision is refused by the guard.

`status` on a state directory that does not exist creates nothing. Python 3 stdlib only.

## What is deliberately not here yet (the systems to add)

| System | What it adds | State |
|---|---|---|
| Senses / actions | action registry; `remember:`, `note <label>:`, `recall:`; external verbs refused before any act (v5.5) | built (Kimi K3) |
| Approval gate | risk declared per action; Amber/Red needs a recorded approval from a different principal (DESIGN.md §4) | next; design folded into DESIGN.md |
| Gate trust fixes | fail-closed PR gate, reviewer-author check | not built |
| Recovery | single-transaction state+events, anchor lag vs tamper, operator-gated re-anchor, pid-start liveness, attempt cap over crashes/rejections/errors (v5.4.2) | built; backup/restore not built |
| Review | nightly self-review over `events` | not built |

v5.4 also checks worker pid start time against pid reuse. v5.4.2 counts every failed attempt (crashed, rejected, unsupported, error) and parks a goal after 3, and `init` refuses to relabel a mismatched schema revision. v5.5 adds the action registry, two new actions and one read-only sense; each criterion is deterministic and computed by the separate verifier.

## Threat model

See THREAT_MODEL.md. In one line: it defends against a faulty or careless worker and partial tampering, not against a principal who can rewrite the whole state directory. The anchor belongs on a host the worker cannot write in production.

Evidence label on every result: `LOCAL PROOF, NOT LIVE VPS VERIFIED`.
