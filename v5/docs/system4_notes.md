# System 4 (approval gate) — builder notes, v5.6

Builder: Kimi K3. Base: Q's v5.5.3 plus G7 (71a2bd1). Branch: `v5.6-system4-approval-gate`.
Evidence label: `LOCAL PROOF, NOT LIVE VPS VERIFIED`. No merge to `main`; nothing pushed.

## Commits (branch `v5.6-system4-approval-gate`, base 71a2bd1)
- `0f86c09` red: `tests/test_system4.py` B1–B8 (19 tests at that commit; on the base every test errors).
- `64e6734` implementation: `core/lequtis.py`, new `core/operator_tool.py`; two more tests added here
  (tamper check, operator CLI refusals) → 21 system 4 tests, 63 total.
- `6e427aa` tests: `import operator_tool` is tolerant so the red run on the base fails per test.
- `75521ed` docs. This was the first delivery; Q reviewed it and ruled consumption in the main DB.
- `e0d0799` red follow-up tests (on 75521ed: 5 failures + 2 errors of 26 in test_system4),
  `0542619` follow-up implementation, `ad18934` follow-up docs → 68 tests.
- `2a5f74b`, `f0c6424`: Q's DESIGN.md amendments (his commits, cherry-picked; DESIGN.md is Q's).
- `8edf15e` red amend tests (`tests/test_system4_amend.py`, 6 tests; 5 fail on f0c6424),
  `8fea239` amend implementation → 74 tests. `tests/test_system4.py` is unchanged since `e0d0799`
  (sha256 c3145797885f8d642d0bc6684e3542ac39fab38e5f548e4d248c5b1ed29b49be).
- `c87a98c` = Q's DESIGN.md 26b3ae7 (rules 6–7 keyed on approval_id; frozen acceptance tests
  B9–B17). `6ca613a` adds `tests/test_system4_followup_frozen.py` written from that frozen text;
  `4d10d7c` adds the `os.geteuid() != 0` assertion Q required as part of the frozen B9.
- Suite: `python3 -m unittest discover -s tests` → 86 tests OK (26 chain + 16 system 3 + 26 system 4
  + 7 amend + 11 frozen follow-up).

## What changed

### `core/lequtis.py`
- `SCHEMA_REVISION = "lequtis-os-kernel-5.6"`; `SCHEMA_55` keeps the old shape text for the guard.
- `RISKS = ("green", "amber", "red")`; `EXPIRY_SECONDS = {"amber": 86400, "red": 3600}`.
- `ACTION_RISK` registry beside `ACTIONS` (`remember`, `note`, `recall` → green).
  `action_risk(action)` returns `None` for an unregistered action, the declared risk if it is in
  `RISKS`, and `amber` for a registered action with no (or an unknown) declared risk — fail closed.
  Kept separate from `ACTIONS` because system 3's tests assert each `ACTIONS` spec has exactly
  `{parse, act, accept}`.
- `approvals_path()`: `LEQUTIS_APPROVALS` if set, else `LEQUTIS_STATE/approvals.db`. `init` never
  creates it. `_approvals_ro()` opens it `mode=ro` URI and returns `None` if the file is absent.
- `os_principal()` → `uid:<uid>:<name>` from `pwd`/`os.getuid()`.
- `_goal_sha256(agenda_id, title, action, risk, accept)` = SHA-256 of canonical JSON
  `{agenda_id, title, action, risk, accept}`.
- Schema: `agenda` gains `risk`, `action`, `goal_sha256` (NOT NULL); `executions` gains
  `worker_principal` and `approval_id` (nullable). `add_goal` computes action/args/risk/accept at
  creation, seals them in the row and in `goal.created`.
- Migrations (both verify the chain against the anchor before any write, refuse otherwise):
  - `lequtis-os-kernel-5.5` with the 5.5 shape → additive: `ALTER TABLE` the five columns, backfill
    each agenda row from its title with the current registry risk (unknown → amber) and its
    `goal_sha256`, append `schema.migrated` (`kind: additive`, `added: [...]`), update revision.
  - `lequtis-os-kernel-5.4` → recorded no-op to 5.5 (shape identical), then the additive step.
    A 5.4 label on an already-5.6 shape is a single no-op to 5.6.
  - Any other mismatched revision or shape: guard refuses. A database labelled 5.6 whose shape is
    not the 5.6 schema (for example an early draft without `executions.approval_id`) is refused.
- `run_once()`: loops over open goals oldest first inside one `BEGIN IMMEDIATE`. Per goal:
  - registered action with risk `green` → claim as before (no approval needed);
  - `amber`/`red` → read the approvals store (read-only handle, closed before any write), first valid
    approval wins; otherwise the first refusal is recorded once as `approval.refused`, the goal is set
    `awaiting_approval`, `goal.awaiting_approval {agenda_id, goal_sha256, risk, action}` is appended,
    no task and no execution are written, and the loop moves on. Nothing claimable →
    `{"status": "awaiting_approval", "agenda_id", "risk", ...}`; nothing at all → idle.
  - unregistered / unsupported verb → claim and park `unsupported_action` as before (not gated).
  - on claim, `worker_principal` is recorded on the execution and, for an approved goal, the
    execution row carries `approval_id`; `goal.claimed` carries `risk` (and `approval_id` when one
    was used) and `approval.consumed` follows in the same transaction. The kernel never writes to
    the approvals store.
- Refusal order (`_approval_refusal`): `approval_already_consumed` (the approval_id is carried by
  an `executions` row, or legacy `consumed_execution_id` is set), `approval_unrecorded` (no chained
  `approval.recorded` with the same id, goal_sha256, agenda_id and approver_principal),
  `approval_expired`, `approval_goal_mismatch` (goal_sha256, action or risk differ),
  `approval_same_principal` (approver principal equals the worker's).
- `verify_chain()` checks the hash chain, then the approval rules, then the anchor.
  `reanchor()` applies the same approval rules before it may move the anchor.
- `status()`: goals carry `id, title, status, risk, action, age_seconds, approval_on_file`;
  `approval_on_file` is true only when `_approval_refusal` would accept an approval for that goal
  under the worker's own principal.

### `core/operator_tool.py` (new)
The only writer of approvals. `record_approval(agenda_id, reason, *, principal=None, by=None,
hours=None, longer_reason=None, method="operator-cli")` and CLI
`approve <agenda_id> --reason <text> [--hours N] [--longer-reason <text>] [--by <name>]`.
Refuses: blank reason; missing goal; unregistered action; green action; stored row not matching its
sealed hash (action/risk); goal status not `open`/`awaiting_approval`; `hours <= 0`; expiry longer
than the risk default without `--longer-reason`. Default Amber 24 h, Red 1 h. Creates the store on
first use (`O_EXCL`, mode 0600, chmod 0600). Inserts the approval row and appends
`approval.recorded` in one transaction (main DB with the store ATTACHed), returns the goal from
`awaiting_approval` to `open`, then syncs the anchor. `principal=` exists for tests; the CLI always
records the OS principal.

## Decisions confirmed by Q (28 Dec)
1. Risk registry as `ACTION_RISK` beside `ACTIONS` (not inside each spec).
2. Operator tool lives in `core/operator_tool.py`, invoked as `python3 core/operator_tool.py approve ...`.
3. Store path `LEQUTIS_STATE/approvals.db`, overridable by `LEQUTIS_APPROVALS`.
4. Approving returns a goal from `awaiting_approval` to `open`.
5. Refused approvals are logged (`approval.refused`) on the next `run_once`, once per approval, and
   do not consume attempts.
6. Consumption: ruled option (2), recorded in the main DB; the kernel keeps a strictly read-only
   handle on the store (see the follow-up section).
7. Migration backfill uses the current registry risk for existing titles (remember/note/recall green;
   unknown → amber); old rows get a sealed `goal_sha256`.
8. Single-user host: worker and operator share one OS principal, so a real approval is refused as
   `approval_same_principal`; the positive branch is proven only with a test-injected principal
   (`uid:4242:approver`). That is the rule working, not a defect.
9. Unregistered actions (including external verbs refused by parse) are still claimed and parked
   `unsupported_action`; they are not gated. Goals migrated from 5.5 backfill `action=unsupported`,
   `risk=amber` and still park `unsupported_action`.

## Follow-up commit (Q ruling 28 Dec, Oracle's two additions)
Q ruled option (2): consumption lives in the main DB and the kernel keeps a strictly read-only handle
on the approvals store. Oracle added that an approval must have a chained `approval.recorded` (ghost
row gap). Both are implemented on top of 75521ed, same v5.6, no DESIGN.md edit.

- `executions` gains `approval_id TEXT` (nullable) in the 5.6 schema and in the additive migration's
  ALTERs and `added` list, in place (not a 5.7 bump; v5.6 was not pushed).
- Consumed = any `executions` row carries that `approval_id` (whatever its later status), or, legacy,
  `approvals.consumed_execution_id IS NOT NULL`. Reason string unchanged: `approval_already_consumed`.
- On claim: the ATTACH/UPDATE/DETACH path is deleted. The executions INSERT carries `approval_id`;
  `goal.claimed` is appended, then `approval.consumed`, in the same transaction.
- Validity also requires the approval id in a chained `approval.recorded` with the same goal_sha256,
  agenda_id and approver_principal; otherwise `approval_unrecorded` (logged as `approval.refused`).
- `verify_chain()` rejects any `approval.consumed` whose approval_id has no `approval.recorded`
  with the same agenda_id and goal_sha256 (`approval_unrecorded`) or an approval_id consumed more
  than once (`approval_replay`), checked after the hash chain and before the anchor. Keyed on
  approval_id, not agenda_id: a goal may consume a second, fresh approval after a rejected attempt.
- `status()` `approval_on_file` uses the kernel's own validity rule.
- Bug found while writing the red tests: when `run_once` returned `awaiting_approval` it committed the
  awaiting/refused events without calling `_sync_anchor()`, so `verify` reported `anchor_behind`
  until the next run. Fixed: the gated return now syncs the anchor.
- Red tests (e0d0799, on 75521ed: 5 failures + 2 errors of 26 in test_system4): (a) store chmod 0444
  -> valid approval still claims and succeeds, `consumed_execution_id` stays NULL, `executions.approval_id`
  = the approval id; (b) reset `consumed_execution_id` to NULL and reopen -> refused
  `approval_already_consumed`, still one execution; (c) B3 assertion updated to the new column;
  (d) row inserted straight into the store -> refused `approval_unrecorded`, no execution, status shows
  approval_on_file false; (e) `verify` rejects a second `approval.consumed` (`approval_replay`) and a
  consumption with no recorded approval (`approval_unrecorded`); schema test asserts approval_id.
- 68 tests OK (26 chain + 16 system 3 + 26 system 4).

### Independent verification (The Borg Queen's checklist, applied to this follow-up)
Finding, recorded as the checklist requires: the acceptance test for this follow-up was written by me
(Kimi K3) from Q's five items and the Oracle's two additions, not by Q before the build. It was frozen
at sha256 c3145797885f8d642d0bc6684e3542ac39fab38e5f548e4d248c5b1ed29b49be after the build. A fresh
verifier subagent receives only that test hash and a clean clone of the delivered bundle; it has not
seen these notes. Q's review and the Oracle's probe remain the independent checks that matter for
sign-off.

## Independent verification of ad18934 (fresh subtask, The Borg Queen's checklist)
- Verifier: fresh subagent, start 16:44:34Z, clean clone of the bundle only, given the bundle sha256
  (4dbf2d25…a926), the frozen test sha256 and the criteria; never these notes.
- Result: 68 tests OK at tip, base 71a2bd1 42 OK; C1–C7, the negative check and the secrets scan
  all PASS; no criterion failed. No secrets, keys or tokens in the bundle.
- Anomalies it raised, all now fixed in 8fea239 with red-first tests in `tests/test_system4_amend.py`:
  A1 a state dir stamped 5.6 by the early draft (no `approval_id`) was not refused → init now
  refuses a 5.6 label on a non-5.6 shape; A2 `reanchor(operator=True)` blessed a chain verify
  rejected (`approval_replay`) → reanchor applies the approval checks; A3 `status()` showed a
  same-principal approval as on file → status uses `_approval_refusal`; A4 `goal.claimed` did not
  carry `approval_id` although these notes said it did → payload fixed.
- Oracle's rule 7 correction (key on approval_id): a rejected approved attempt followed by a fresh
  approval and a successful retry consumes two approvals for one goal and must verify ok; test added.
  `verify` also rejects one approval_id carried by two `executions` rows.
- Doc corrections from the report: test count at `0f86c09` is 19 (21 from `64e6734`); the r1
  ATTACH/UPDATE text is replaced above; README no longer has a machine path or a stale sentence.

## Frozen follow-up acceptance test (Q, DESIGN.md 26b3ae7 lines 240–280)
- Frozen section sha256: 4f3aba1bfbaff8fdbff465e0c2d15c5b0ae27d01d0232acf976db996c3022c5b.
- `tests/test_system4_followup_frozen.py` sha256 c06adbc5422445307df238fb2de2b44ad508292dd69072fa065e7c8fd72e7459
  (11 tests: B9–B15 and B17; B16 is the red run). `tests/test_system4.py` unchanged (c3145797…b49be).
- FINDING (freeze order, B16): Q published the frozen text at 16:54Z, after the follow-up
  implementation (0542619) and the amend (8fea239) already existed. The file was written from the
  frozen text and its hash was not changed after posting, but this is not a pre-implementation
  freeze. Red receipt with the final file on 75521ed: 11 tests, 7 failures + 3 errors; B15 passes
  there (the retry path already worked on 75521ed). On 0542619 three of eleven still fail
  (B13 goal-hash case, B14 second-execution case, B17), on 8fea239 one (B17), green from cb5ac44.
- Coverage gaps noted by the verifier: B13's frozen test does not exercise an agenda_id mismatch
  (the kernel refuses it, probed); B17's test checks the two named strings and a secret regex, not
  every absolute path. The bundle history still contains an early README with a machine path
  (removed at cb5ac44); the tip is clean.

## Second independent verification (r5, tip 4d10d7c; fresh subtask, start 16:56:23Z)
- Hashes confirmed: bundle cf904bcc…fabba, DESIGN section 4f3aba1b…2c5b, frozen file c06adbc5…2e7459,
  test_system4.py c3145797…b49be; id -u 1000. 85 tests OK at tip, base 42 OK.
- C1, C2, C3, C5, C6, C7, NEG, SEC: PASS with raw read-back (SQL trace shows the store opened
  mode=ro with one SELECT and unchanged sha256; legitimate retry verifies ok; reanchor refuses).
- C4: FAIL (narrow) — `status()` passed the stored agenda.goal_sha256/action/risk while `run_once`
  recomputes them from the live title, so after a title edit status showed approval_on_file true
  while run_once refused approval_goal_mismatch. Fixed: status() now recomputes action, risk and
  goal hash from the live title exactly as run_once does; red-first test added to the amend file.
- B9–B15, B17 PASS; B16 NOT PROVEN (see finding above). Stale "74 tests" count in README and these
  notes corrected.
