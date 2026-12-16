# LeQutisOS

Canonical GitHub home: **https://github.com/Darkpecas/lequtis-os**

LeQutis is a proactive, autonomous, self-improving AI partner.

LeQutis owns identity, memory, agenda, skills, evidence and evolutionary history.
Models and tools are replaceable workers — never senior to LeQutis.

## Where the body of work lives

External stores are evidence feeds, not senior authority:

| Store | Role |
| --- | --- |
| **GitHub `Darkpecas/lequtis-os`** | Canonical runtime / kernel home |
| Google Docs / Google Drive | Main durable prose + attachments |
| iCloud | Mobile chats / backups / Files |
| ChatGPT / Gemini | Conversation corpora (workers) |
| NotebookLM | Grounded research notebooks |
| Obsidian + personal graph SOPs | SOPs and personal knowledge graph |

```sh
python3 core/lequtis.py sources list
python3 core/lequtis.py assimilate          # docs/evidence
python3 core/lequtis.py ingest              # knowledge/inbox/<source_id>/
python3 core/lequtis.py gates               # LIVE LOOP gate ledger
python3 core/lequtis.py seed-gates          # open/partial gates → agenda
```

Google Drive is often connected in Desktop Cursor but **not** in a given cloud
agent run. If Drive MCP shows `needsAuth`, drop Doc exports into
`knowledge/inbox/google_docs/` instead of re-prompting auth.

## Architecture

- `core/` — living kernel + autonomous loop
- `knowledge/` — source registry (`SOURCES.yaml` / `SOURCES.json`)
- `database/` — persistent state schema
- `tests/` — disposable integration evidence
- `docs/evidence/` — assimilated export pack
- `state/` — runtime SQLite WAL DB (gitignored)
- `logs/` — runtime logs (gitignored)

## Autonomous loop

```
NOTICE → THINK → CHOOSE → ACT → OBSERVE → EVALUATE → LEARN → REMEMBER → UPDATE AGENDA
```

Every phase emits a hash-chained audit event.

## Quick start

```sh
python3 core/lequtis.py init
python3 core/lequtis.py goal "Inspect kernel status via autonomous loop"
python3 core/lequtis.py loop
python3 core/lequtis.py verify
python3 core/lequtis.py verify-independent
python3 core/lequtis.py parity
python3 core/lequtis.py skills propose "example-skill"
python3 core/lequtis.py search "LeQutis"
python3 tests/autonomous_loop_test.py
python3 tests/test_skills_verifier_parity.py
./doctor.sh
```

`doctor.sh` and `tests/smoke.sh` use disposable state and do not touch an
existing LeQutis database. Use the read-only Hermes host preflight when checking
an existing installation.

Host vs phone roles: see repo-root `COMPUTER_REQUIREMENTS.md`.

Disposable tests never touch production state. Set `LEQUTIS_STATE` to point at a temp directory.

## Cognitive workers (THINK / CHOOSE)

Replaceable workers rank and propose; **ACT stays the safe registry**.

```sh
# default
LEQUTIS_WORKER=deterministic python3 core/lequtis.py loop

# external JSON script worker
LEQUTIS_WORKER=script LEQUTIS_WORKER_SCRIPT=/path/to/worker.py python3 core/lequtis.py loop

# OpenAI-compatible HTTP worker (optional)
LEQUTIS_WORKER=openai LEQUTIS_WORKER_URL=https://api.openai.com/v1/chat/completions \
  LEQUTIS_WORKER_MODEL=gpt-4o-mini LEQUTIS_WORKER_API_KEY=... python3 core/lequtis.py loop
```

Unsafe proposals are rejected and fall back to deterministic policy.

## Kernel hardening (lequtis-os-kernel-4)

LOCAL PROOF, NOT LIVE VPS VERIFIED.

These controls sit on the current kernel. Existing commands, `LEQUTIS_STATE`, and `LEQUTIS_ROOT` still work. `LEQUTIS_DB` selects the database file when it is set; otherwise the file remains `$LEQUTIS_STATE/lequtis.db`.

- An existing database whose columns or `identity.schema_revision` are not `lequtis-os-kernel-4` fails closed. `status` and `init` exit 3 with `schema guard` and do not write.
- A `lequtis-os-kernel-3` database stays at that revision until `python3 core/lequtis.py migrate`. Migrate is explicit, idempotent when already current, and refused for any other shape. The migration and its `schema.migrated` event commit together.
- `goal --key <key> <title>` replays the same title as one agenda row. The same key with a different title is a conflict.
- `cancel --key <key> agenda <id>` or `cancel --key <key> execution <id>` records one hash-chained cancellation. The same key and request replays. A later result commit for a cancelled execution is rejected.
- `run-once` writes one allowlisted artifact and asks `core/verifier_main.py`, a separate process, to check its path, hash, and correlation id. The verifier does not read the worker self-report. A rejected verdict leaves the agenda incomplete.
- `recover` does not take a lease whose process is still alive. After that process is killed, `complete` with the old lease token cannot finish the agenda.
- `verify` exits 1 when the event chain is invalid. `verify-events` still exits 1 in that case.

`run.sh` calls `python core/lequtis.py daemon 900`. `daemon` repeats `run-once`.

## Safe actions

Registered actions only: `inspect_status`, `store_note`, `ping`, `deliberate_fail`.
No arbitrary destructive system execution.

## Brahma Evo

Brahma Evo is a research candidate only. Its licence forbids importing its source into LeQutis. Patterns may be independently reimplemented under LeQutis governance — never as a rival sovereign brain.

## Operating capabilities (UNVERIFIED proposal)

A proposed, not-yet-live set of LeQutis operating rules is in
`docs/OPERATING_CAPABILITIES.md`. It covers a voice memo with every
reply to Alan alongside the text, the shared-memory ledger principle,
multi-tool continuity, and truth, purity and integrity as operational
rules.

**Status:** UNVERIFIED. **Source:** Grok voice session 2026-12-06, relayed
by Alan (source citation only). These rules cannot become VERIFIED until
the originating Steward stress test (staging, 2026-12-06) passes and Alan
confirms. They must not be treated as a live kernel change. Applying them
to this repository needs Alan's explicit yes for that exact change, then a
Builder draft PR and a Verifier check. Production changes still need the
SOP v2.5 triple gate (LeQutisOS + TBQ + Alan).

The shared-memory ledger is a principle. GitHub plus the evidence ledger
stay canonical. Tool-export checks compare the supplied checksum strings
and freshness flags; they do not yet compute a SHA-256 or measure age.
This document is a projection. Details not yet captured are labelled as
such.
