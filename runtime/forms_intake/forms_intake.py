#!/usr/bin/env python3
"""Host-side forms intake. Stdlib only. Never executes submitted text.

sync    copy new submissions from a checkout of the private intake repo into
        knowledge/inbox/forms/ (which `lequtis.py ingest` already indexes).
promote operator-approved only: turn ONE submission into an agenda item via
        `lequtis.py goal --key forms:<id>` (idempotent). Nothing auto-approves.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,90}")
MAX_BYTES = 65536
REQUIRED = {"submission_id", "source", "form", "fields", "status"}


def validate(obj):
    if not isinstance(obj, dict) or not REQUIRED <= set(obj):
        raise ValueError("bad_submission_shape")
    if not ID_RE.fullmatch(str(obj["submission_id"])) or obj["status"] != "awaiting_approval":
        raise ValueError("bad_submission_id_or_status")
    if not isinstance(obj["fields"], dict):
        raise ValueError("bad_fields")
    return obj


def _write_once(inbox, obj):
    target = inbox / (obj["submission_id"] + ".json")
    raw = (json.dumps(obj, sort_keys=True, ensure_ascii=False) + "\n").encode()
    try:
        fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except FileExistsError:
        if target.is_symlink() or target.read_bytes() != raw:
            raise RuntimeError("existing_intake_conflict")
        return False
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return True


def sync(intake_repo, inbox):
    intake_repo, inbox = Path(intake_repo), Path(inbox)
    if not inbox.is_dir() or inbox.is_symlink():
        raise RuntimeError("inbox_must_preexist_as_real_directory")
    src = intake_repo / "forms"
    new = skipped = 0
    for p in sorted(src.glob("*.json")) if src.is_dir() else []:
        if p.is_symlink() or p.stat().st_size > MAX_BYTES:
            skipped += 1
            continue
        try:
            obj = validate(json.loads(p.read_text(encoding="utf-8")))
        except (ValueError, OSError):
            skipped += 1
            continue
        new += 1 if _write_once(inbox, obj) else 0
    return {"new": new, "skipped": skipped}


def title_for(obj):
    first = next((str(v) for v in obj["fields"].values() if str(v).strip()), "")
    return ("Form " + str(obj["form"]) + ": " + first)[:200].replace("\n", " ").strip()


def promote(inbox, submission_id, state=None):
    if not ID_RE.fullmatch(submission_id):
        raise ValueError("bad_submission_id")
    path = Path(inbox) / (submission_id + ".json")
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(submission_id)
    obj = validate(json.loads(path.read_text(encoding="utf-8")))
    env = dict(os.environ)
    if state:
        env["LEQUTIS_STATE"] = str(state)
    r = subprocess.run([sys.executable, str(ROOT / "core" / "lequtis.py"), "goal", "--key",
                        "forms:" + submission_id, title_for(obj)],
                       capture_output=True, text=True, env=env, timeout=60)
    return {"returncode": r.returncode, "stdout": r.stdout.strip(), "title": title_for(obj)}


def main(argv):
    inbox = os.environ.get("LEQUTIS_FORMS_INBOX", str(ROOT / "knowledge" / "inbox" / "forms"))
    if argv[:1] == ["sync"] and len(argv) == 2:
        print(json.dumps(sync(argv[1], inbox)))
    elif argv[:2] == ["promote", "--approve"] and len(argv) == 3:
        out = promote(inbox, argv[2])
        print(json.dumps(out))
        return out["returncode"]
    else:
        print("usage: forms_intake.py sync <intake_repo_checkout> | promote --approve <submission_id>", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
