# LeQutis phone app

A free, private, **read-only** iPhone app for LeQutis: Today (agenda and open
gates), Memory (search), Evidence (audit chain with a verified badge) and
Status. It runs on the same device as the kernel (the A71 in Termux), reads a
copy of the kernel database, and never writes to it.

## Run it (Termux)

```sh
cd ~/LeQutisOS
sh app/run-termux.sh          # first run asks you to set a PIN (6+ digits)
```

By default it listens on `127.0.0.1:8787`. To reach it from your iPhone, bind
to the phone's Wi-Fi or Tailscale address, never all interfaces:

```sh
LEQUTIS_APP_HOST=100.x.y.z sh app/run-termux.sh     # your Tailscale IP
```

`0.0.0.0` is refused unless you pass `--allow-any`.

| Setting | Env var | Default |
| --- | --- | --- |
| Address | `LEQUTIS_APP_HOST` | `127.0.0.1` |
| Port | `LEQUTIS_APP_PORT` | `8787` |
| PIN file | `LEQUTIS_APP_PIN_FILE` | `~/.lequtis-app/pin` |
| Kernel DB | `LEQUTIS_DB` / `LEQUTIS_STATE` | same as the kernel |

Reset the PIN with `python3 -m app.set_pin`.

## Use it away from home (free)

1. Install **Tailscale** on the A71 and on the iPhone (free personal plan) and
   sign in to the same account.
2. Run the app bound to the A71's Tailscale IP (shown in the Tailscale app).
3. On the iPhone open `http://<tailscale-ip>:8787` in Safari.

## Add to the Home Screen (iPhone)

Safari → Share → **Add to Home Screen**. It opens full screen like an app.

## Keep the A71 awake

`run-termux.sh` takes a Termux wake lock when `termux-wake-lock` exists. Also
set Termux's battery setting to "Unrestricted" in Android settings, or the
server may be stopped when the screen is off.

## Safety

- Read-only: it opens a copy of the DB (WAL included) and has no write routes.
  Its tests check the DB file is byte-identical after use.
- PIN is stored scrypt-hashed, outside the repo, file mode 0600. Five wrong PINs
  lock that client for five minutes.
- Pages are served with a strict content security policy; data is rendered as
  text, never as HTML.
- Offline: only the app shell is cached. Data is never cached for a cold offline
  open, because the PIN cannot be checked offline.
- The repo is public: never commit your PIN file or `state/`.

## Tests

```sh
python3 -m unittest tests.test_app_store tests.test_app_auth tests.test_app_server tests.test_app_run_script
node tests/app_screenshots.js     # needs Playwright; writes docs/evidence/app/
```
