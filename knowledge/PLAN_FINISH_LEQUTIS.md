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

## Status, 8 Dec 2026 23:30 UTC

- **Facts settled (step 0, done).** Her canonical memory is `/var/lib/lequtis/lequtis.db`
  (2,142 events, chain intact). `/opt/lequtis/state/lequtis.db` is an unused leftover.
- **Server code rescued (done).** The live server ran code that was not on GitHub: commit
  941a37f (`canonical_approval.py`), `approved_note_loop.py`, a `status()` fix in
  `core/lequtis.py`, all of `/opt/lequtis-mcp` and 9 systemd units. All of it is on branch
  `server/rescue-20261208T215515Z`. The kernel parts are now merged into PR #77, so a deploy
  of main will no longer wipe her approval system. `open-agent/` (156 MB) is a third-party
  public project, deliberately not copied.
- **Backup + isolated restore test: PASS (done).** `runtime/backup/lequtis_backup_verify.py`
  takes an online SQLite backup, restores it in a throwaway folder and checks integrity, row
  counts, every chain link and the tip. Copy kept at `/root/lequtis_backups/` (root only).
  Still to do: encrypt it with Alan's password and put copies in iCloud Drive and On My iPhone.
- **PR #76 merged** after a reviewer pass on its exact head.
- **Health file says `healthy: False`** only because the checkout has uncommitted edits
  (`checkout_dirty`). Heartbeat, status and chain all pass. Deploying fixes it.
- **Server disk is 89% full** (86 of 96 GB). Check before deploy.

## Rules adopted from the 8 Dec technical-priorities handoff

- No deploy until an encrypted off-server backup exists **and** has been restored and checked.
- The reviewer gate stays closed. A PR merges only with a reviewer **pass on its current head**;
  a pass on an older head, or a pass from another reviewer, does not count. Outages are waited out.
- Prove the phone reaches the real runtime, not a static page: one iPhone message lands in her
  memory with a receipt, her reply comes back, and it survives closing and reopening the app.

## Steps

| # | Step | Who | Needs Alan's yes | State |
|---|---|---|---|---|
| 0 | Read-only server check | Claude script | Yes (given) | **Done** |
| 0b | Rescue server-only code to GitHub | Claude | Yes (given) | **Done** |
| 1 | PR #77 points at the canonical DB; server code merged in; backup script added | Claude | No (repo) | **Done**, awaiting reviewer pass |
| 2 | Merge #76, then #77 on a reviewer pass for #77's current head | Claude, with Alan's standing yes | Given 8 Dec | #76 **done** |
| 3 | Encrypted off-server backup (iCloud Drive + On My iPhone) + hPanel snapshot | Alan sets password; Claude encrypts and sends | **Yes** | Backup + restore PASS; encryption waits on password |
| 4 | Deploy: stage merged main in /opt/lequtis-next, test against a **copy** of her memory, switch, install the 03:00 nightly timer, one line in the 11:00 briefing. One-command rollback. Orca, OpenHuman, Hermes, AB Bot untouched. Check disk first. | Claude | **Yes** | Waits on 2 and 3 |
| 5 | Telegram "yes / no / later" → `lequtis.py answer`; approval route for the `awaiting_approval` intake rows (server already has `canonical_approval.py`) | Claude | **Yes** to deploy | |
| 6 | Live loop proof: issue #20 (one Hermes → LeQutis loop, receipt, fresh-session read-back, no duplicate, clean recovery) and the phone-to-agent test | Claude + Alan's phone | — | |
| 7 | Three real nights in a row (reset rule) plus one deliberate restart | Automatic | No | Wakes, Survives |
| 8 | Evolves: one real answer changes the next night | Alan answers once | — | Evolves |
| 8b | A71 census: read-only inventory of the original Termux build before anything moves | Alan runs the read-only script | **Yes** | |
| 9 | Housekeeping: rotate Telegram + OpenRouter keys, spend limit 0, SOP v2.7, issue #58 TBQ governance | Alan (keys), Claude (docs) | Keys are Alan only | |
| 10 | iPhone app (PWA) showing verified state only | Claude | **Yes** | |

## Not in this plan (parked, on purpose)

Swarms, Liquid Neurology, Kernel-5 memory graph, FreeLLMAPI, OmniRoute, 25-expert runtime,
Orca dispatch. All are specs. They wait until the six tests pass.
