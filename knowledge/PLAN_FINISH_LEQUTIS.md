# Plan: finish LeQutis (Route 1)

Written 8 Dec 2026 after reading the key Drive documents (see DRIVE_MAP.md).
Rule throughout: nothing goes live without Alan's yes; snapshot before any server change; zero spend.

## What the reading changed

- The 17 Nov Progress Review shows the real kernel was deployed with its canonical
  database at **/var/lib/lequtis/lequtis.db**: Hermes writes to it through `lequtis_intake`,
  `lequtis-mcp.service` reads it, and `lequtis-health.timer` checks it every 15 minutes.
- The file read on 8 Dec (/opt/lequtis/state/lequtis.db, 1 event) is probably the repo's
  default path, not her real memory. The plan must not point the nightly review at the wrong file.
- Server-side loop already proven twice (17 Nov). Still open from that work: the phone-side
  Telegram message (G06), an approve tool (intake rows wait in `awaiting_approval` forever),
  resilience (G05), Doc/TBQ closure (G07).

## Steps

| # | Step | Who | Needs Alan's yes | Closes |
|---|---|---|---|---|
| 0 | **Settle the facts, read-only.** One script prints: which DB files exist with their event counts and latest event, the `LEQUTIS_DB` each service uses, live commit and local edits, Hermes MCP wiring. One screen of output. | Claude writes it, Alan runs it once | Yes (read-only) | Ends the guessing |
| 1 | Point PR #77 at the canonical DB (unit `Environment=LEQUTIS_DB=...`), retest. Add a backup check to the nightly review (online SQLite backup + restore test, per the Memory Map). | Claude | No (repo only) | — |
| 2 | Merge PR #76 (reviewer fix), then PR #77. | Alan | **Yes** | CI green |
| 3 | hPanel snapshot + online SQLite backup of the canonical DB. | Alan (snapshot), script (backup) | **Yes** | Safety net |
| 4 | Deploy: stage merged main in /opt/lequtis-next, run doctor + tests against a **copy** of the canonical DB, switch, install the 03:00 nightly timer, add one line to the 11:00 briefing. Rollback = switch back (one command). Orca, OpenHuman, Hermes untouched. | One script, Alan runs it | **Yes** | Wakes (night 1) |
| 5 | Telegram reply hook: "yes / no / later" → `lequtis.py answer`. Same hook gives the `awaiting_approval` items an approve route. | Claude builds and tests virtually; deploy as step 4 | **Yes** to deploy | Hears, Asks, Acts, G06 |
| 6 | Three real nights in a row (reset rule), plus one deliberate restart. | Automatic; Claude reads the receipts | No | Wakes, Survives |
| 7 | Evolves on the live system: one real answer changes the next night. | Alan answers once | — | Evolves |
| 8 | Housekeeping: rotate Telegram + OpenRouter keys, spend limit 0, fix the DB path in the specs, SOP v2.7 (VPS is the execution node). | Alan (keys), Claude (docs) | Keys are Alan only | Security |
| 9 | iPhone app (PWA) showing verified state only. | Claude | **Yes** | Step 5 of the route |

## Not in this plan (parked, on purpose)

Swarms, Liquid Neurology, Kernel-5 memory graph, FreeLLMAPI, OmniRoute, 25-expert runtime,
Orca dispatch. All are specs. They wait until the six tests pass.
