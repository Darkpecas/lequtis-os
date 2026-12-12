#!/usr/bin/env sh
# Start the LeQutis phone app (read-only). Works in Termux and on any POSIX shell.
# Env: LEQUTIS_APP_HOST (default 127.0.0.1), LEQUTIS_APP_PORT (default 8787),
#      LEQUTIS_APP_PIN_FILE (default ~/.lequtis-app/pin), LEQUTIS_DB / LEQUTIS_STATE.
cd "$(dirname "$0")/.." || exit 1

PIN_FILE="${LEQUTIS_APP_PIN_FILE:-$HOME/.lequtis-app/pin}"
if [ ! -f "$PIN_FILE" ]; then
  if [ -t 0 ]; then
    python3 -m app.set_pin || exit 2
  else
    echo "no PIN set: run 'python3 -m app.set_pin' first" >&2
    exit 2
  fi
fi

if command -v termux-wake-lock >/dev/null 2>&1; then
  termux-wake-lock
fi

exec python3 -m app.server "$@"
