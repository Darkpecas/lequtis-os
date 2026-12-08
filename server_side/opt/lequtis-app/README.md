# LeQutis App

A mobile-first, installable PWA that shows the LeQutis kernel and Hermes
conversations on this machine. WhatsApp and Telegram feeds stay read-only.
The composer sends text into a dedicated **LeQutis App** Hermes session via
`hermes chat` (it does not inject into the WhatsApp or Telegram threads).
The floating orb can be dragged; a tap toggles auto-play voice.

## Layout

- `server.py` — stdlib-only HTTP server, binds **127.0.0.1:8780** only.
- `static/index.html`, `styles.css`, `app.js`, `presence.js` — PWA shell
  (Channels / App+WhatsApp+Telegram feed, composer, floating orb, Status).
- `var/audio/` — transcoded AAC/M4A clips for in-app playback (not Hermes).
- `static/manifest.webmanifest`, `static/sw.js` — manifest + service worker
  (shell cached offline; API data is network-first, never fabricated).
- `static/icons/` — original generated PNG icons (192, 512).
- `lequtis-app.service` — systemd unit (Restart=on-failure).

## Endpoints

- `GET /` — PWA shell.
- `GET /api/status` — real data from `/var/lib/lequtis/status.json`.
- `GET /api/pending` — agenda rows with status `awaiting_approval`, read from
  `/var/lib/lequtis/lequtis.db` in read-only mode.
- `GET /api/events?limit=N` — last N ledger events (default 20, max 100).
- `GET /api/conversations` — latest WhatsApp and Telegram sessions from
  `/root/.hermes/state.db` (read-only) plus connection state.
- `GET /api/conversations/{session_id}/messages?limit=N&after=&before=` —
  user and assistant text only. No tool traces.
- `GET /api/audio/{message_id}` — her voice for that assistant message, as
  AAC/M4A (from a matched `/root/.hermes/audio_cache` clip, or Piper
  `en_GB-cori-medium` on demand). iOS-safe MIME `audio/mp4`.
- `POST /api/chat` — the only write route. JSON `{"text":"..."}` (max 4000
  characters). Continues the named Hermes session "LeQutis App" via the
  local CLI. One in-flight request, 10 messages per 10 minutes, 120s
  timeout. Loopback-only (the process binds 127.0.0.1; also rejects
  non-loopback clients). Does not expose the Hermes dashboard on :35443.
- PUT/PATCH/DELETE, and any other POST path, still return 405.

## Rollback

A pre-composer copy of this tree is at
`/root/LeQutis_Docs/lequtis-app-pre-composer-20261117T175647Z`.

```
systemctl stop lequtis-app.service
rm -rf /opt/lequtis-app
cp -a /root/LeQutis_Docs/lequtis-app-pre-composer-20261117T175647Z /opt/lequtis-app
systemctl start lequtis-app.service
```


## Security

- Loopback-only bind (`127.0.0.1`). No public exposure.
- No auth because it is loopback / tailnet-only. Do not enable Funnel.
- Kernel and Hermes DBs still open read-only (`mode=ro`, `PRAGMA query_only=ON`).
- The composer is the only write path; it shells out to `hermes chat` and
  never talks to :35443.
- Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.

## What public exposure would need later

To open this on an iPhone away from the VPS, Alan would need, in order:

1. A Caddy reverse proxy (or equivalent) with HTTPS on a chosen hostname,
   proxying to `127.0.0.1:8780`.
2. Authentication in front of the app (e.g. Caddy basicauth or a bearer
   token) before any port is opened.
3. A deliberate firewall rule — no 0.0.0.0 binds anywhere.

None of that is done now. Do not expose this service without Alan's approval.

## Running

```bash
systemctl daemon-reload
systemctl enable --now lequtis-app.service
curl -s http://127.0.0.1:8780/api/status | head
```

## Tailscale (private phone access)

Alan approved using Tailscale (free personal plan) so the iPhone can reach this
loopback app over the tailnet only. Funnel is not enabled. Tailscale SSH is off.
sshd was not changed.

After the VPS is logged into the tailnet, this command (also applied by
`lequtis-app-tailnet-serve.service` once login succeeds) serves HTTPS on the
tailnet to the local app:

```
tailscale serve --bg --https=443 http://127.0.0.1:8780
```

The app itself remains bound to 127.0.0.1:8780. It is not published on the
public internet.
