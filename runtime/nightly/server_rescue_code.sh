#!/usr/bin/env bash
# LeQutis server code rescue. Leaves /opt/lequtis, her memory and every
# service untouched. It copies the server-only code (commit 941a37f plus the
# uncommitted edits) into a temporary clone and pushes it to a NEW GitHub
# branch, server/rescue-<time>. Nothing is merged. Databases, venvs, .env and
# key files are never copied. If GitHub refuses the push, it leaves one
# archive in /root and says so.
set -uo pipefail
TS=$(date -u +%Y%m%dT%H%M%SZ)
BR="server/rescue-$TS"
WORK=$(mktemp -d)
SRC=/opt/lequtis
echo "== LeQutis code rescue $TS =="

git clone -q "$SRC" "$WORK/repo" || { echo "FAIL: could not clone $SRC"; exit 1; }
cd "$WORK/repo"
git -C "$SRC" diff --binary HEAD > "$WORK/local.diff"
[ -s "$WORK/local.diff" ] && git apply --whitespace=nowarn "$WORK/local.diff"
# Untracked code files only: no databases, environments, keys or caches.
git -C "$SRC" ls-files --others --exclude-standard \
  | grep -Ev '(\.db|\.db-wal|\.db-shm|\.sqlite|\.env|\.pem|\.key|secret|token|/venv/|__pycache__|\.pyc)' \
  | while read -r f; do mkdir -p "$(dirname "$f")"; cp -p "$SRC/$f" "$f"; done
# Server-only helpers that live outside the repo (code and unit files only).
mkdir -p server_side/opt server_side/systemd
for d in lequtis-mcp lequtis-app; do
  [ -d "/opt/$d" ] || continue
  (cd "/opt/$d" && find . -path ./venv -prune -o -type f \( -name '*.py' -o -name '*.sh' -o -name '*.html' -o -name '*.js' -o -name '*.css' -o -name '*.md' \) -print) \
    | while read -r f; do mkdir -p "server_side/opt/$d/$(dirname "$f")"; cp -p "/opt/$d/$f" "server_side/opt/$d/$f"; done
done
cp -p /etc/systemd/system/lequtis-*.service /etc/systemd/system/lequtis-*.timer server_side/systemd/ 2>/dev/null
# Safety net: refuse to push anything that looks like a secret.
if grep -rIlE '(sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|ghp_[A-Za-z0-9]{30,}|[0-9]{8,10}:AA[0-9A-Za-z_-]{30,}|BEGIN [A-Z ]*PRIVATE KEY)' . --exclude-dir=.git >/dev/null; then
  echo "STOP: something that looks like a secret was found. Nothing pushed."; exit 2
fi
git add -A
git -c user.name="LeQutis server" -c user.email="server@lequtis.invalid" \
  commit -qm "Server rescue $TS: 941a37f + uncommitted edits + server-side helpers" || echo "(nothing new to commit)"
echo "Files rescued:"; git show --stat --format= HEAD | tail -25
if git push -q "$(git -C "$SRC" remote get-url origin)" "HEAD:refs/heads/$BR" 2>/dev/null; then
  echo "PUSHED to GitHub branch: $BR"
else
  tar czf "/root/lequtis_rescue_$TS.tgz" -C "$WORK" repo
  echo "GitHub push refused. Archive saved: /root/lequtis_rescue_$TS.tgz ($(du -h "/root/lequtis_rescue_$TS.tgz" | cut -f1))"
fi
echo "Health file:"; python3 -c "import json;s=json.load(open('/var/lib/lequtis/status.json'));print({k:v for k,v in s.items() if not any(x in k.lower() for x in ('key','token','secret','pass'))})"
rm -rf "$WORK"
echo "Done. /opt/lequtis, her memory and all services were not touched."
