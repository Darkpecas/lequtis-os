#!/usr/bin/env python3
"""LeQutis memory backup + isolated restore test.

Reads her live memory with SQLite's online backup API (safe while she runs;
never copies the live WAL file). Writes only under the backup folder. Then it
restores the compressed copy into a throwaway folder and proves it matches:
integrity check, row counts per table, every hash-chain link and the chain
tip. Exit 0 only when the restore test passes.

Run on the server (first run 8 Dec 2026: PASS, 2142 events, 173 KB):
    python3 runtime/backup/lequtis_backup_verify.py
Overrides: LEQUTIS_DB (source), LEQUTIS_BACKUP_DIR (destination).
"""
import hashlib, json, lzma, os, shutil, sqlite3, sys, tempfile, time
from pathlib import Path

SRC = os.environ.get("LEQUTIS_DB", "/var/lib/lequtis/lequtis.db")
BASE = Path(os.environ.get("LEQUTIS_BACKUP_DIR", "/root/lequtis_backups"))


def fingerprint(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        fp = {"integrity": c.execute("PRAGMA integrity_check").fetchone()[0]}
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        fp["rows"] = {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        rows = c.execute("SELECT seq, previous_hash, event_hash FROM events ORDER BY seq").fetchall()
        fp["chain_links_broken"] = sum(1 for a, b in zip(rows, rows[1:]) if b[1] != a[2])
        fp["chain_tip"] = rows[-1][2] if rows else None
        fp["events_digest"] = hashlib.sha256("".join(r[2] for r in rows).encode()).hexdigest()
        return fp
    finally:
        c.close()


def main() -> int:
    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out = BASE / ts
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(BASE, 0o700)

    snap = out / "lequtis.db"
    src = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
    dst = sqlite3.connect(snap)
    try:
        src.backup(dst)
    finally:
        dst.close(); src.close()
    fp_snap = fingerprint(snap)

    packed = out / f"lequtis-{ts}.db.xz"
    with open(snap, "rb") as f, lzma.open(packed, "wb", preset=9) as g:
        shutil.copyfileobj(f, g)
    sha = hashlib.sha256(packed.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as tmp:
        restored = Path(tmp) / "restored.db"
        with lzma.open(packed, "rb") as f, open(restored, "wb") as g:
            shutil.copyfileobj(f, g)
        fp_rest = fingerprint(restored)

    ok = fp_snap == fp_rest and fp_rest["integrity"] == "ok" and fp_rest["chain_links_broken"] == 0
    snap.unlink()  # keep only the compressed copy
    for p in out.iterdir():
        os.chmod(p, 0o600)
    manifest = {"created_utc": ts, "source": SRC, "file": packed.name,
                "size_bytes": packed.stat().st_size, "sha256": sha,
                "restore_test": "PASS" if ok else "FAIL", "fingerprint": fp_rest}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({k: v for k, v in manifest.items() if k != "fingerprint"}, indent=2))
    print("rows:", fp_rest["rows"])
    print("chain:", "intact" if fp_rest["chain_links_broken"] == 0 else "BROKEN",
          "| tip", (fp_rest["chain_tip"] or "")[:16])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
