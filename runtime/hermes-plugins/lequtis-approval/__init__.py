"""LeQutis human approval via gateway slash commands.

The gateway dispatches these commands BEFORE any model turn, and passes the
platform's own SessionSource. The model never sees or calls them, so it cannot
claim to be Alan. The sender must be on the existing Hermes allowlist
(WHATSAPP_ALLOWED_USERS / TELEGRAM_ALLOWED_USERS), in a direct chat, not a bot,
not relayed. Anything else is refused and nothing is written.

v1.1 (9 Dec 2026): /lq_yes, /lq_no, /lq_later answer her nightly question
(the one Hermes delivers at 11:00), and /lq_question shows it again. The
kernel decides which question is open; this plugin only passes the tap on.
"""
from __future__ import annotations

import json
import os
import re
import subprocess

CLI = "/usr/local/sbin/lequtis-approve"
ENV_FILE = "/root/.hermes/.env"
PLATFORM_ENV = {"whatsapp": "WHATSAPP_ALLOWED_USERS", "telegram": "TELEGRAM_ALLOWED_USERS"}
KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

# Her kernel, with her canonical memory (the same settings as lequtis-nightly.service).
LEQUTIS_PY = "/opt/lequtis-venv/bin/python"
LEQUTIS_CLI = "/opt/lequtis/core/lequtis.py"
LEQUTIS_ENV = {"LEQUTIS_ROOT": "/opt/lequtis", "LEQUTIS_STATE": "/var/lib/lequtis"}


def _allowlist(var: str) -> set[str]:
    raw = os.environ.get(var)
    if raw is None:
        try:
            with open(ENV_FILE, encoding="utf-8") as fh:
                for line in fh:
                    k, sep, v = line.strip().partition("=")
                    if sep and k.strip() == var:
                        raw = v.strip().strip('"').strip("'")
        except OSError:
            raw = None
    out = set()
    for item in (raw or "").split(","):
        item = item.strip().lstrip("+")
        if item and item != "*":
            out.add(item)
    return out


def _norm_user(platform: str, user_id: str) -> str | None:
    if platform == "whatsapp":
        num, at, domain = user_id.partition("@")
        if at and domain != "s.whatsapp.net":
            return None
        return num.lstrip("+") if num.lstrip("+").isdigit() else None
    return user_id if user_id.isdigit() else None


def sender_check(source) -> tuple[bool, str]:
    """(allowed, reason). Uses only gateway-supplied platform metadata."""
    if source is None:
        return False, "no_source"
    platform = getattr(getattr(source, "platform", None), "value", None)
    var = PLATFORM_ENV.get(platform or "")
    if var is None:
        return False, "platform_not_allowed"
    if getattr(source, "chat_type", None) != "dm":
        return False, "not_direct_chat"
    if getattr(source, "is_bot", False) is not False:
        return False, "bot_sender"
    if getattr(source, "delivered_via_upstream_relay", False) is not False:
        return False, "relayed"
    uid = _norm_user(platform, str(getattr(source, "user_id", "") or ""))
    if not uid:
        return False, "no_sender_id"
    if platform == "telegram" and str(getattr(source, "chat_id", "")) != uid:
        return False, "not_own_dm"
    allowed = _allowlist(var)
    if not allowed:
        return False, "allowlist_empty"
    if uid not in allowed:
        return False, "sender_not_allowlisted"
    return True, platform + ":" + uid


def _message_ref(platform: str, source) -> str:
    mid = str(getattr(source, "message_id", "") or "nomsgid")
    return re.sub(r"[^\x21-\x7e]", "_", f"{platform}:msg:{mid}")[:200]


def _run(args: list[str]) -> dict:
    proc = subprocess.run([CLI, *args], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "{}")
    except (ValueError, IndexError):
        return {"ok": False, "reason": "cli_output_unreadable"}


def _run_lequtis(args: list[str]) -> dict:
    """Run her kernel CLI and read its one JSON line. Never raises."""
    env = {**os.environ, **LEQUTIS_ENV}
    try:
        proc = subprocess.run(
            [LEQUTIS_PY, LEQUTIS_CLI, *args],
            capture_output=True, text=True, timeout=60, env=env, cwd=LEQUTIS_ENV["LEQUTIS_ROOT"],
        )
        out = proc.stdout.strip()
        return json.loads(out.splitlines()[-1]) if out else {"ok": False, "reason": "no_output"}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {"ok": False, "reason": "kernel_unreachable"}


def _decide(raw_args: str, source, reject: bool) -> str:
    ok, who = sender_check(source)
    verb = "reject" if reject else "approve"
    if not ok:
        return f"⛔ LeQutis {verb} refused ({who}). Only Alan's own allowlisted chat can do this."
    parts = (raw_args or "").strip().split(None, 1)
    if not parts or not KEY.fullmatch(parts[0]):
        return f"Usage: /lq_{verb} <key>" + (" [reason]" if reject else "") + "   (see /lq_pending)"
    key = parts[0]
    platform = who.split(":", 1)[0]
    ref = _message_ref(platform, source)
    args = [key, "--by", "alan-" + platform, "--authorized-by", ref,
            "--channel", "gateway-command", "--sender", who]
    if reject:
        args.append("--reject")
        if len(parts) > 1:
            args += ["--reason", re.sub(r"[^\x20-\x7e]", "?", parts[1]).strip()[:200] or "none"]
    res = _run(args)
    if res.get("ok"):
        return f"✅ LeQutis {key}: {res.get('status')} (event {str(res.get('event_hash',''))[:12]}…)"
    return f"❌ LeQutis {key}: not changed ({res.get('reason', 'error')})"


def _approve(raw_args, *, source=None):
    return _decide(raw_args, source, reject=False)


def _reject(raw_args, *, source=None):
    return _decide(raw_args, source, reject=True)


def _pending(raw_args, *, source=None):
    ok, who = sender_check(source)
    if not ok:
        return f"⛔ refused ({who})."
    proc = subprocess.run([CLI, "--list"], capture_output=True, text=True, timeout=60)
    try:
        items = json.loads(proc.stdout)["pending"]
    except (ValueError, KeyError):
        return "❌ could not list pending records"
    if not items:
        return "LeQutis: nothing awaiting approval."
    return "LeQutis awaiting approval:\n" + "\n".join(f"• {i['idempotency_key']} — {i['title']}" for i in items[:20])


# -- Her nightly question -----------------------------------------------------

AFTER = {
    "yes": "She keeps it at the top and will prepare it for your approval.",
    "no": "She won't raise it again for 30 days.",
    "later": "She'll keep it, lower down the list.",
}


def _answer(verdict: str, source) -> str:
    ok, who = sender_check(source)
    if not ok:
        return f"⛔ LeQutis answer refused ({who}). Only Alan's own allowlisted chat can do this."
    platform = who.split(":", 1)[0]
    res = _run_lequtis(["answer-open", verdict, platform, _message_ref(platform, source)])
    if res.get("ok") and res.get("duplicate"):
        return (f"✅ Already noted: {verdict.upper()} to “{res.get('question', '')}”. "
                f"Nothing new stored (memory {str(res.get('memory_id', ''))[:8]}).")
    if res.get("ok"):
        return (f"✅ Noted: {verdict.upper()} to “{res.get('question', '')}”\n"
                f"{AFTER[verdict]} (memory {str(res.get('memory_id', ''))[:8]})")
    if res.get("reason") == "no_open_question":
        return "LeQutis: there's no open question right now. Nothing was stored."
    return f"❌ LeQutis: answer not stored ({res.get('reason', 'error')})."


def _yes(raw_args, *, source=None):
    return _answer("yes", source)


def _no(raw_args, *, source=None):
    return _answer("no", source)


def _later(raw_args, *, source=None):
    return _answer("later", source)


def _question(raw_args, *, source=None):
    ok, who = sender_check(source)
    if not ok:
        return f"⛔ refused ({who})."
    q = _run_lequtis(["question", "--json", "--deliver"])
    if not q.get("open"):
        return "LeQutis: no open question. Nothing needs you."
    return f"LeQutis ({q.get('date')}): {q.get('text')}\n\nTap one:  /lq_yes   /lq_no   /lq_later"


def register(ctx):
    ctx.register_command("lq-approve", _approve, description="LeQutis: approve a canonical record (Alan only)", args_hint="<key>")
    ctx.register_command("lq-reject", _reject, description="LeQutis: reject a canonical record (Alan only)", args_hint="<key> [reason]")
    ctx.register_command("lq-pending", _pending, description="LeQutis: list records awaiting approval (Alan only)")
    ctx.register_command("lq-yes", _yes, description="LeQutis: YES to her nightly question (Alan only)")
    ctx.register_command("lq-no", _no, description="LeQutis: NO to her nightly question (Alan only)")
    ctx.register_command("lq-later", _later, description="LeQutis: LATER to her nightly question (Alan only)")
    ctx.register_command("lq-question", _question, description="LeQutis: show her open question (Alan only)")
