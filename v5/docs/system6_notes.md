# System 6 (memory lifecycle) — build notes, v5.7

Schema: `SCHEMA_REVISION` becomes `lequtis-os-kernel-5.7`. Additive migration 5.6 → 5.7:
`memory` gains `status TEXT NOT NULL DEFAULT 'active'`, `superseded_by TEXT`,
`content_sha256 TEXT`. The chain is verified against the existing anchor before anything is
written (as v5.5.2 did); existing rows are backfilled `status='active'`, `superseded_by NULL`,
`content_sha256 = sha256(content)`; one chained `schema.migrated` (`from` 5.6, `to` 5.7,
`kind: additive`, `added: [memory.status, memory.superseded_by, memory.content_sha256]`); the
anchor is synced. `SCHEMA_56` (the 5.6 shape, kept in `core/lequtis.py`) is used to recognise a
5.6 state dir; a database labelled 5.6 whose shape is neither 5.6 nor current is refused by the
shape guard. A 5.5 dir goes 5.5 → 5.6 → 5.7 (two additive events); a 5.4 label on the current
shape is still one recorded no-op straight to 5.7.

## Frozen acceptance test (Q DESIGN at d1080e3, §"System 6 acceptance tests M1–M14 (FROZEN)",
## lines 458–506, section sha256 2517b9719e17dfd80417dcd7bdcfa7df355e1466801302bc4d1fca447441c367)

- Written from Q's frozen text and the §5.2a rulings as `tests/test_system6_frozen.py`, committed
  alone at 429eb01 on branch system6-memory (parent 2b6b222, system 5 r3 tip) with sha256
  8bbc2b561541e457b1fb9a86119ea02cc30a60587ae05aaa2fb717b4893ad57a, posted to the group before any
  implementation commit. Red receipt on 2b6b222 (clean worktree, only that file copied in, uid
  1000): 13 tests, 10 failures + 2 errors. M13 clean tree already green on the base.
  Unchanged since the hash (8bbc2b56…57a).
- Conventions disclosed with the hash: M1's criterion is `memory_equals` carrying kind
  `episodic`; M9 parses the source of each registered action's `act` for `FROM memory` and
  requires any reader other than recall or forget to be at least amber; M11 runs the full suite
  in a subprocess and skips inside a child run; M13 skips DESIGN.md, the frozen follow-up file,
  the frozen system 5 file and itself. M6 uses a real v5.6 state dir built by the system 5 r3
  code (3 memory rows: one semantic, two note:todo; 33 events), gzipped as a fixture.
- M12 red first is the red receipt above.

## FINDINGs (test changes after a freeze)
- FINDING S6-1 (Q ruling 28 Dec 20:27 UTC, test-only, no core change): `tests/test_system6_frozen.py`
  M10 `test_m10_forgotten_event_carries_id_and_hash_not_text`. The original assertion
  `assertNotIn("4321", json.dumps(p))` scanned the whole `memory.forgotten` payload, which carries
  three random uuid4 fields (memory_id, execution_id, correlation_id) besides content_sha256; one
  full run failed when a memory_id happened to contain "4321" (about 1 in 770 runs, Oracle). M10
  now pins the payload keys to those four and scans only the content-bearing fields. File sha256
  9f1a22d6 (was 8bbc2b56); frozen DESIGN M section 2517b971 unchanged.

- FINDING 4 (accepted, Q ruling 28 Dec 18:07 UTC): `tests/test_system5_frozen.py` G9. The
  original system 5 test text, quoted here as the system 5 record: "G9 Migration. A real v5.6
  state dir (965663f: two green goals run, one amber awaiting) opened by system 5 code migrates
  additively, `verify` ok, no event lost, anchor consistent." As written at r3 the test
  (`test_g9_real_v56_state_dir_opens_as_is`, sha faa7774f…) asserted `after == before`, zero
  `schema.migrated`, revision stays 5.6 and the anchor file unchanged. Under system 6 the schema
  is 5.7, so per Q's ruling the test is now
  `test_g9_real_v56_state_dir_migrates_additively_to_57`: the 20 events are an unchanged prefix,
  exactly one `schema.migrated` 5.6 → 5.7 (additive), anchor consistent (events and tip match
  the chain), verify ok with 21 events; the follow-up (a new goal runs, verify ok) is kept.
  File sha256 faa7774f… → 37484f9797aced1a333acf4288f8bdcc049ef2c1b6cd15395359b71de230808f. No
  other test in that file changed.
- FINDING 5 (accepted, same ruling): `tests/test_system4.py` (sha c3145797…) hard pin. The
  assertion `SCHEMA_REVISION == lequtis-os-kernel-5.6` is replaced by the chain
  5.5 → 5.6 → 5.7 ending at `lequtis.SCHEMA_REVISION`; the migration list expectation is
  `[(5.5, 5.6, additive), (5.6, SCHEMA_REVISION, additive)]`; `mig[0]["added"]` and every other
  line are unchanged. File sha256 c3145797… → f781af117d8a84308bd46e0a2e77b0fcd7e4b2f3ba7a7844b2c9677c90ec188d.
- FINDING 6 (disclosed, NOT pre-accepted — Q asked for the two above; these are the further
  pins that system 6's registry necessarily moves): `tests/test_system3.py` (sha e8eaf31c…).
  Three lines in the A2 tests: the registry set now includes `log` and `forget`; the
  `ACCEPT_TYPES` set now includes `memory_forgotten`; the "every criterion type is seen" check
  becomes a subset check because this test runs only the three system 3 goals while `forget:` is
  red and `log:` is a system 6 action. No other line changed. File sha256 e8eaf31c… →
  52c7a2ac28f451322cab17517e2077eac2b387be85518e1953df329226afebc1. If Q prefers, the
  alternative is a system 6 test file of its own for these pins, leaving test_system3 untouched.

## What was built

- Kinds: `remember:` semantic (unchanged), `note <label>:` note:<label> (unchanged), `log: <text>`
  episodic (new, green under the recorded option-b ruling, always appends, never deduplicated;
  criterion `memory_equals` with `kind: episodic`). `note <label>:` of a kind that has an active
  row supersedes it only on acceptance, in the same transaction as the accepted insert: old row
  `status='superseded'`, `superseded_by` = new id, one `memory.superseded` event; a rejected new
  note leaves the old row active. A superseded or forgotten row is never superseded again.
  Same-label rule (Q ruling 18:46 UTC): only notes of the same kind `note:<label>` supersede
  each other; different labels are independent (`note todo:` and `note shopping:` both stay
  active; a second `note todo:` supersedes the todo note only).
- `remember:` of text already active (an active semantic row with the same content) is a no-op
  success: no new row, one `memory.unchanged` event naming the active row, goal completes.
- `forget: <exact text>` is red: no approval → `awaiting_approval`, nothing changed, no event.
  With a valid approval the verifier first checks `memory_forgotten` (at least one active row
  with `content_sha256 == sha256(text)`, else `memory_absent` and nothing is changed), then the
  kernel in one transaction marks every matching active row `forgotten`, blanks its content to
  `''` keeping `content_sha256`, appends one `memory.forgotten` per row carrying only
  `memory_id` and `content_sha256` (never the text), with `PRAGMA secure_delete = ON` and a WAL
  checkpoint (truncate) after commit. `recall` reads active rows only (`memory_present` requires
  an active row); the verifier's recall check is active-only too.
- Every accepted memory row (remember, note, log) carries `content_sha256 = sha256(content)` and
  a `memory.created` event {memory_id, kind, content_sha256}.
- Lifecycle is reconstructed, not trusted: `_memory_check` in `verify_chain` (and in `reanchor`)
  rebuilds each row's expected status, `superseded_by` and kind from the `memory.created`,
  `memory.superseded`, `memory.forgotten` and `memory.unchanged` events; any disagreement is
  `memory_status_mismatch`. Hashes: active and superseded rows must have
  `sha256(content) == content_sha256`; a forgotten row must have content `''` and keep the hash
  recorded in its `memory.created`; a mismatch is `memory_hash_mismatch`.
- A `memory_absent` verdict (a recall that finds nothing, a forget that matches nothing) fails
  closed as before: the goal stays open, the attempt counts, and the queue moves on to the next
  open goal in the same `run_once` call so one missing recall does not block the goals behind it.
  `run_once` returns that first failure if nothing else ran. If a later goal returns a
  non-idle result in the same call, that result is returned with `prior_failure`
  {agenda_id, status, reason} taken from the earlier failure (Q ruling 28 Dec 18:56 UTC,
  after CoS's probe); the failed goal stays open with its attempt counted, and a spent red
  approval needs a fresh approval to retry.
- New event types, all chained: `memory.created`, `memory.unchanged`, `memory.superseded`,
  `memory.forgotten`.

## Recorded limits (not papered over)

- **Forget is logical erasure of the memory row, not redaction of history.** The
  `memory.forgotten` event carries only id and hash, but the immutable chain is not rewritten:
  the same text can remain in `agenda.title`, the `goal.created` payload, `tasks`, the
  `execution.acted` payload for a recall or forget (the forget action records only the hash and
  matching ids, the recall action records ids), and any other event that quoted it. `PRAGMA
  secure_delete = ON` plus a WAL checkpoint is logical cleaning, not forensic erasure: old bytes
  can survive in backups and on storage media.
- **Migration trust boundary** (Oracle, 17:23 UTC; wording tightened 18:53 UTC): any active row
  that has no `memory.created` event — on a migrated database or one created at 5.7 — is
  accepted as a backfilled active row whose `content_sha256` must equal `sha256(content)`.
  `verify` therefore cannot tell a backfilled row from one hand-inserted by SQL. Accepted for
  carrying old memory forward; same class as the anchor stored beside the database. A future
  tightening for Q: a per-database flag set at migration could refuse such rows on databases
  created at 5.7.
- A superseded or forgotten row keeps its content (superseded) or its hash (forgotten); the
  row's `content_sha256` is the hash of the original text and is what `forget:` matches on.
- `remember:` idempotence matches on active semantic rows by content only; two `remember:` of
  the same text with different whitespace are different texts.
- Only `recall` and `forget`'s own match read `memory` content (M9, source-level); any future
  action that reads memory must be at least amber. `_act_forget` reads the matching ids by hash,
  `_act_recall` reads ids by content, neither returns stored content in its event.
- Anchor key return (CoS note): once a keyless `anchor-signing off` has happened, putting the
  key back makes `verify` report `anchor_unauthenticated` until the next event re-signs the
  anchor. Consistent with key-is-authority and fail closed.

## Extra (non-frozen) tests

`tests/test_system6_extra.py`, written after the implementation (no red-first claim): forget
matches every active row with the hash and no others, a second forget finds nothing; a forget
with no match changes nothing; a rejected note leaves the old row active with no
memory.superseded; memory.unchanged changes no status and a remember after forget appends a
new row; verify catches an edited superseded row and a forgotten row whose content was put
back; a memory_absent failure does not block the queue; the 5.6 → 5.7 migration refuses a
chain that does not reproduce the anchor and leaves the database untouched.
r2 additions (Q review gap, non-frozen): note labels are independent and a same-label note
supersedes only its own label; two identical `log:` rows are both blanked by one forget with
two memory.forgotten and verify ok; a forget of absent text with an approval fails closed
memory_absent with no memory.forgotten and memory unchanged; an approved forget of absent
text with a log: goal queued behind it returns succeeded for the log goal with
prior_failure {agenda_id of the forget goal, failed, memory_absent} attached.

## Result

- Full suite from a fresh clone at the implementation commit: 135 tests, OK (115 prior + 13
  frozen system 6 + 7 extra). M11 and G10 subprocess runs included. r2 adds 4 extra tests and the prior_failure line in run_once:
  139 tests.
- Evidence label: LOCAL PROOF, NOT LIVE VPS VERIFIED.
