# System 5 (gate trust) — build notes, v5.6.1-in-place

Schema: unchanged. `SCHEMA_REVISION` stays `lequtis-os-kernel-5.6` (Q ruling §5.1a, commit 32d4940):
no bump, no migration event, the pinned assertion in the frozen `tests/test_system4.py` is untouched.

## Frozen acceptance test (Q DESIGN 38f1932, §"System 5 acceptance tests G1–G12", lines 347–395,
section sha256 c8618d53f85e2d27425f1f7ae8e4150dc1337a893adbf696149488631b02e09d; unchanged at 32d4940)

- Written from Q's frozen text as `tests/test_system5_frozen.py`. First committed as fd2818e with
  sha256 e065529b75e006d1f3391476e59f6809fab2ea6d5556ee9508f390be79fb0b0c, red on 965663f:
  23 tests, 16 failures + 1 error (clean worktree at 965663f with only that file, uid 1000).
- FINDING 1 (test-file typo, after the freeze hash was posted): G8's attempt-budget test indexed a
  `(type, payload)` tuple as a dict; changed one line to `e[1]["attempts"]` in commit after the
  implementation. New sha256 7975dfd4bbb53327335cb7b14984d70f643bb01543d63af6f4f55d4ee7908498.
  The frozen wording (DESIGN) is untouched; this is a test-code fix, logged as required. Q accepted
  it: no assertion changed, 7975dfd4 is the frozen point.
- FINDING 2 (Oracle's probe of 7cf922f, 18:03 UTC; Q ruling 18:07 UTC): anchor downgrade bypass.
  With a key set on a signed state, a DB+anchor-file writer could set identity
  anchor_signing='off' by SQL (no event, no operator flag), strip mac and rewrite the chain;
  verify returned ok with anchor_authenticated false. Cause: _anchor_auth trusted the identity
  row before the key. Fix (no schema change): whenever LEQUTIS_ANCHOR_KEY_FILE is set a valid mac
  is required whatever the identity row says; without a key, signing 'off' is honoured only when
  the chain holds a genuine anchor.signing event from anchor_signing_off (operator true, method
  operator-cli, non-blank reason) AND the identity row agrees with the chain; any disagreement
  is anchor_unauthenticated. _write_anchor signs whenever the key is configured. G3b added to
  tests/test_system5_frozen.py (two new tests at the end of the class, no existing test changed):
  file sha256 now faa7774fd050f85102678b87055c988b1f63c82cdb3b591206217d97d2d77372.
  Red receipt for G3b on the pre-fix implementation 3838690: 2 tests, 2 failures (both returned
  ok true, anchor_authenticated false); green after the fix: 25 tests OK in the frozen file.
- FINDING 3 (Q probe of f899606, ruling 18:15 UTC): `anchor-signing off` while the key was set
  reported {"ok": true, "signing": "off"} but was a silent no-op — _write_anchor kept signing and
  reset the identity row to 'on', so the chain recorded a decision that did not take effect and a
  later key loss gave anchor_unauthenticated. Fix: anchor_signing_off returns {"ok": false,
  "reason": "key_present"} when anchor_key_path() is not None (whether or not the file exists),
  before any DB write; CLI exits 1. New non-frozen file tests/test_system5_extra.py (4 tests:
  key set → key_present with no event and row on; key path set, file missing → key_present;
  operator_decision_required still first; keyless off takes effect and the key returning signs
  again). Red on f899606: a FAIL, b ERROR (traceback from the missing key on resync); green
  after the fix. tests/test_system5_frozen.py and test_system4*.py untouched by r3.
- RECORDED LIMIT (Q, 18:07 UTC): _reopen_check is a shape check on event fields, not proof of
  operator action. A forged goal.reopened appended via lequtis.event() passes verify once the
  anchor is resynced (it leaves anchor_behind until reanchor). It holds only while the anchor is
  authenticated: with a signed anchor a DB-only forger cannot resync the anchor.
- Conventions disclosed to the group before the first run and recorded in the file docstring:
  reopen is tried on `core/operator_tool.py` then `core/lequtis.py`; G1 parses `core/lequtis.py`
  with ast (SQL write table names + sqlite3.connect arguments); G12 skips DESIGN.md and the two
  frozen test files whose own text names the machine path it forbids.
- G9 fixture: a real v5.6 state dir built by the 965663f code (two green goals run, one amber
  awaiting, 20 events, anchor 20), carried compressed in the test file.

## What was built

- G1 Kernel cannot write: unchanged read-only handle (`mode=ro` URI) on the approvals store; no
  ATTACH anywhere in `core/lequtis.py`; absent store -> awaiting_approval, no exception; 0444 store
  still claims (B9 green).
- G2 Store permissions: `_ensure_store()` refuses a symlinked store path (`is_symlink` before and
  after creation, O_EXCL|O_NOFOLLOW), refuses a world-writable or symlinked parent, file 0600.
- G3 Anchor MAC: `LEQUTIS_ANCHOR_KEY_FILE` (must be outside the state dir; inside refused with
  SystemExit before any anchor is written). `_write_anchor` stores `mac = HMAC-SHA256(key,
  canonical({events, tip}))` and records `anchor_signing='on'` in identity. `verify` reports
  `anchor_authenticated` true/false; `anchor_mac_mismatch` on a flipped tip or mac;
  `anchor_unauthenticated` when the mac is missing/malformed with a key set, or when a state dir
  recorded `anchor_signing='on'` is opened without a key file.
- G4 Signing off: `anchor-signing off --operator --reason <text>` (kernel CLI) appends one
  `anchor.signing` event {signing: off, previous, operator_reason, ts, operator: true,
  method: operator-cli}, sets `anchor_signing='off'`; verify then ok with anchor_authenticated false.
  Without --operator and a non-blank reason: exit 1, reason `operator_decision_required`.
  While `LEQUTIS_ANCHOR_KEY_FILE` is set, off is refused with exit 1, reason `key_present`
  (checked after operator_decision_required, before any write): nothing appended, row unchanged.
  The turn-off procedure is: unset the key and take it out of service, run `anchor-signing off
  --operator --reason '<why>'`, then verify → ok true, anchor_authenticated false.
- G5 `reanchor` runs the same anchor authentication as verify before anything else: it refuses
  `anchor_unauthenticated` / `anchor_mac_mismatch` and never blesses an unsigned anchor.
- G6/G7 `tools/pr_gate.py <pr.json>`: a checklist helper, not a lock (docstring and --help say so).
  Payload shape per §5.1a: {reviewer, review_commit, head_sha, merged, required_checks, checks}.
  Exit 0 {"ok": true} only for reviewer Oracle / Chief of Staff / Alan, review_commit == head_sha,
  every required check "success", merged false; else exit 1 {"ok": false, "reason": ...} and no
  traceback. Reasons: reviewer_not_allowed, reviewer_is_author (Q), stale_review, check_missing:<n>,
  check_not_green:<n>, pr_merged, missing_field:<f>, malformed_json, malformed_field:<f>.
- G8 Operator reopen: `reopen <agenda_id> --operator --reason <text>` (kernel CLI; operator_tool has
  no reopen command) moves a parked goal to open and appends `goal.reopened` {agenda_id,
  previous_status, operator_reason, ts, operator: true, method: operator-cli}. Refused
  `not_parked` for any other status, `operator_decision_required` without the flag or a non-blank
  reason. A reopened amber/red goal still needs a fresh approval. `verify` (and reanchor) refuse a
  `goal.reopened` without operator: true, method operator-cli, non-blank reason and
  previous_status parked (`reopen_not_operator`).
- Attempts are reconstructed from the chain, never from a counter: `_attempts_since_reopen` counts
  chained execution.failed and execution.recovered events for the goal since its last chained
  goal.reopened; recover() and fail() use it. `verify` reconstructs the count the same way and
  refuses a recorded count lower than the reconstructed one (`attempts_without_reopen`).
  No prior attempt is erased; a reopen restarts the budget because the chained event resets it.
- G9 no schema bump: a real v5.6 state dir opens as-is, events identical, no schema.migrated.
- G12 clean tree: no machine paths (outside DESIGN.md and the two frozen files that name the path
  they forbid), no secret patterns, tests/ and docs/ included.

## Limits (recorded, not papered over)

- The PR gate is a checklist helper, not identity: all agents push through one GitHub account and
  anyone can write a payload. The real control on main is branch protection plus Alan's GO GATE.
- The anchor key file is read by the kernel whenever the operator sets the env var; whoever can
  set that env var and read the key can sign an anchor. It defends against a DB-only writer, not
  against a principal who controls the process environment.
- Attempt counts are reconstructed from chained events; a goal with an execution.failed recorded
  with a count higher than reconstructed is accepted (only a lower count is refused).
- A reopened goal that is amber and had an approval on file still needs a fresh approval: the old
  approval's goal_sha256 is unchanged, but its consumption is per approval_id in the executions
  table; a goal reopened after a failed attempt has no valid approval left on file unless a fresh
  one is recorded (an approval whose attempt failed was consumed; the operator records a new one).

Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED. 111 tests green after the G3b fix
(86 prior + 25 in the frozen system 5 file: 23 original + 2 G3b).
