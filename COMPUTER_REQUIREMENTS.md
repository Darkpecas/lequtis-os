# COMPUTER_REQUIREMENTS

Status: owner-approved host decision; host facts below are unverified on the live host.

## Decision

- **Always-on host:** the existing Hostinger VPS (also runs Hermes).
- **Samsung A71 / Termux:** read-only evidence source and builder. Its production
  database is NOT migrated until the owner has reviewed the evidence.
- **iPhone (iOS 26.4):** control surface only (Claude Code tab, GitHub Mobile,
  Blink/Tailscale SSH, Shortcuts, forms). No kernel runs on the phone.

## Host requirements (from the repo audit)

- Linux with `/proc` (the liveness check needs it). Native Windows is unsupported.
- python3 3.11+ (CI covers 3.11, 3.12, 3.13), standard library only. No pip installs.
- `sqlite3` module with WAL support.
- `git` (the golden-master check calls `git ls-files`), POSIX shell, `fcntl`.
- Optional: `gh`, PyYAML (fallback parser exists), Hermes CLI.

## Host facts to record (TBD, owner or connector to fill in)

- Hostinger plan name / vCPU / RAM / disk: TBD
- OS and version: TBD
- Datacenter region (GDPR: prefer EU): TBD
- Headroom alongside Hermes: TBD

## Run rules

- Set `LEQUTIS_STATE` explicitly to a path on the host. Never point it at the A71 database.
- Replace the Termux-only `run.sh` / `heartbeat.sh` on this host with a systemd
  unit running `python3 core/lequtis.py daemon 900`.
- Secrets: only `LEQUTIS_REVIEWER_API_KEY` is needed in CI. Others are optional.
- Backups: Litestream (or equivalent) to an EU-region bucket; verify region first.
- Access from the phone: Tailscale + SSH key only; no password login.

## Out of scope for this file

- Any change to `core/` or `database/schema.sql` (needs a proposal and a
  golden-master re-seal).
