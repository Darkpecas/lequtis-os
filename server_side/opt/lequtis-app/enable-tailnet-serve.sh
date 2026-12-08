#!/bin/bash
# Wait until this node is logged into the tailnet, then serve LeQutis App v1
# over Tailscale HTTPS only. Never enables Funnel. Never changes sshd or Tailscale SSH.
set -euo pipefail
PATH=/usr/sbin:/usr/bin:/sbin:/bin

echo "waiting for Tailscale login before serving 127.0.0.1:8780 on the tailnet"
while true; do
  state="$(tailscale status --json 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin).get("BackendState",""))' || true)"
  if [ "$state" = "Running" ]; then
    tailscale serve --bg --https=443 http://127.0.0.1:8780
    echo "tailscale serve configured: https://<this-node> -> http://127.0.0.1:8780 (tailnet only, no Funnel)"
    exit 0
  fi
  echo "pending login (BackendState=${state:-unknown})"
  sleep 15
done
