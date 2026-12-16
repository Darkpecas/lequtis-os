# Forms intake spine

Tally form or Apple Shortcut -> Cloudflare Worker -> **private** GitHub intake repo
-> host sync into `knowledge/inbox/forms/` -> operator-approved promotion to the agenda.

Nothing here executes submitted text, and nothing auto-approves. Submissions stay
`awaiting_approval` until you run `promote --approve <id>`. No change to `core/` or
`database/schema.sql`, so the golden master is untouched.

## Parts

- `worker/index.js` Worker. Holds the only GitHub token (fine-grained, Contents: write, one private repo).
- `forms_intake.py` stdlib host script: `sync` and `promote`.
- `tests/test_forms_intake.py` disposable tests (state in a temp dir).

## Setup (not done yet; needs your accounts)

1. Create a **private** repo for intake (not `Darkpecas/lequtis-os`, which stays free of personal data).
2. Deploy the Worker (Cloudflare dashboard works from iPhone Safari). Set secrets
   `GITHUB_TOKEN`, `TALLY_SIGNING_SECRET`, `CAPTURE_SECRET` and var `INTAKE_REPO`.
3. In Tally, add a webhook to `https://<worker>/tally` with the signing secret.
4. Shortcut: POST JSON `{"title": "...", "body": "..."}` to `/capture` with header
   `Authorization: Bearer <CAPTURE_SECRET>`.
5. On the host (own `LEQUTIS_STATE`, never the A71 database):
   ```sh
   mkdir -p knowledge/inbox/forms
   git -C ~/lequtis-intake pull --ff-only
   python3 runtime/forms_intake/forms_intake.py sync ~/lequtis-intake
   python3 core/lequtis.py ingest
   python3 runtime/forms_intake/forms_intake.py promote --approve tally-<id>
   ```

## Unverified (check before trusting)

- Tally's signature header name and encoding (implemented as base64 HMAC-SHA256 of the raw body in `tally-signature`) were not confirmed against live Tally docs here.
- GitHub returning 422 for an existing path is relied on for duplicate detection.
- The Worker has no automated test beyond a Node smoke call of its normalisers; it has not been deployed.
- Free-tier limits and Tally pricing changed during research; confirm on the vendor pages.
