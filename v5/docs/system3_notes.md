# System 3 (senses / actions) — builder notes, v5.5

Builder: Kimi K3. Base: v5.4.1 (b549336). Branch: `v5.5-senses`. Evidence label:
`LOCAL PROOF, NOT LIVE VPS VERIFIED`. No merge to `main`.

## What changed

- `core/lequtis.py`
  - `ACTIONS` registry: each action is `{parse, act, accept}`. `_parse_action` refuses
    external verbs first, then asks each registered action's `parse`.
  - Actions:
    - `remember: <text>` — unchanged behaviour; criterion `memory_equals` (kind `semantic`).
    - `note <label>: <text>` — labelled note; kind `note:<label>`; criterion `note_equals`
      (kind, label, text all sealed). Label grammar `[a-z][a-z0-9_-]{0,31}`; anything
      else is not guessed and parks as `unsupported_action`.
    - `recall: <text>` — read-only sense over persisted `memory`; writes no staging row;
      appends `execution.observed`; criterion `memory_present` (fails closed with
      `memory_absent` when nothing matches).
  - `EXTERNAL_VERBS` (send, email, buy, order, pay, call, post, delete, publish, upload,
    transfer, book, subscribe, deploy, run, ...): a goal starting with one is refused by
    parse before any act. The task is `unsupported`, the goal is parked, no artifact, no
    staging, and the `execution.failed` event records `refused: external_side_effect`
    and the verb.
  - Attempt cap: every failed attempt (rejected, crashed, unsupported) counts. The goal
    returns to `open` while `attempts < MAX_ATTEMPTS` (3) and is `parked` at 3.
    `recover()` uses the same count for crashes. `execution.failed` and
    `execution.recovered` events now carry `attempts` alongside `goal_status`.
  - `SCHEMA_REVISION` is now `lequtis-os-kernel-5.5`. Same pattern as earlier bumps: an
    existing 5.4 database is refused by the schema guard. Local proof state only; no
    migration was written because none was asked for.
- `core/verifier_main.py`
  - `ACCEPT_TYPES` exported: `memory_equals`, `note_equals`, `memory_present`.
  - Each criterion has its own check function; unknown types are still
    `unsupported_criterion`; malformed criteria are `criterion_malformed`.
- `tests/test_system3.py` — 16 tests, written before the implementation and committed
  red first (f11599e: 10 fail, 4 error on v5.4.1).

## Acceptance tests (DESIGN.md section 3)

- A1 red first: `tests/test_system3.py` at f11599e fails on v5.4.1; passes at the
  implementation commit.
- A2 criterion declared: every action's `accept` type is in `verifier_main.ACCEPT_TYPES`;
  its hash equals the execution row `criterion_sha256` and the single `criterion.sealed`
  event. Registry shape test.
- A3 rejection leaves nothing: forced rejection for `note` and `recall` leaves staging 0,
  memory unchanged, goal `open`; after 3 rejections the goal is `parked` and `run_once`
  is idle. Events carry attempts 1, 2, 3 and goal_status open, open, parked.
- A4 sealed criterion: rewriting payload, staging and artifact together is rejected with
  `criterion_seal_mismatch` and `criterion_event_mismatch`; staging kind tamper gives
  `memory_kind_mismatch`; recall artifact inventing a memory id gives
  `artifact_memory_ids_mismatch`.
- A5 no external side effect: 15 external goals across send/email/buy/order/pay/call/post/
  delete/publish/upload/transfer/book/subscribe/deploy are refused with
  `unsupported_action`, parked, no memory, no staging, no artifacts directory created;
  `execution.failed` carries `refused: external_side_effect` and the verb. External words
  inside a local action are only text. No registered action is in `EXTERNAL_VERBS`.
- A6 full suite: 20 existing + 16 new = 36 tests, green from a fresh clone.

## Notes for the designer

- `recall` is a read-only sense: it succeeds only when the memory is present; absence is
  `memory_absent`, not a "not found" success. If a "not found is a valid answer" sense is
  wanted later, that is a separate criterion type (`memory_absent` or a policy flag) —
  not done here.
- The attempt cap lives in `fail()` and `recover()` and counts `tasks.status='failed'`
  per agenda. A parked goal has no CLI to reopen it yet; reopening is an operator
  decision and belongs with system 4 or later.
- The external-verb list is a parse-time refusal list, not a classifier. It is
  deliberately broad and only ever refuses; it never enables anything.
- `SCHEMA_REVISION` bumped to 5.5; existing 5.4 state dirs are refused by the guard.
- The Oracle's notes on DESIGN.md (A3 paired with the cap, A5 gate trust, roadmap swap)
  are for the designer to fold into DESIGN.md; I did not edit DESIGN.md or README.md.
