#!/usr/bin/env python3
"""
LeQutis App — PWA backend.
Binds 127.0.0.1:8780. Serves static PWA + JSON APIs.
Loopback / tailnet only; no public bind. WhatsApp and Telegram
feeds stay read-only. One write route, POST /api/chat, continues
a dedicated 'LeQutis App' Hermes session via the Hermes CLI.
On-demand Kokoro audio (4c emma+alice, speed 1.05) is transcoded for iOS. Piper is the automatic fallback.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import re
import sqlite3
import subprocess
import sys
import socket
import struct
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
STATUS_JSON = Path("/var/lib/lequtis/status.json")
DB_PATH = "file:/var/lib/lequtis/lequtis.db?mode=ro"
HERMES_DB = "file:/root/.hermes/state.db?mode=ro"
HERMES_STATE = Path("/root/.hermes/gateway_state.json")
HERMES_AUDIO = Path("/root/.hermes/audio_cache")
AUDIO_GEN = "kokoro-4c-v1"
AUDIO_OUT = ROOT / "var" / "audio" / AUDIO_GEN
PIPER_MODEL = Path("/root/.hermes/cache/piper-voices/en_GB-cori-medium.onnx")
PIPER_CFG = Path("/root/.hermes/cache/piper-voices/en_GB-cori-medium.onnx.json")
FFMPEG = "/usr/bin/ffmpeg"
TTS_CLI = Path("/opt/lequtis-tts/bin/lequtis-tts")

PORT = int(os.environ.get("LEQUTIS_APP_PORT", "8780"))
HOST = "127.0.0.1"

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
AUDIO_LOCK = threading.Lock()
PIPER_BIN_CACHE: list[str | None] = [None]
SYNTH_CAP = 1500
SPOKEN_TAIL = " That is the gist, principal. The rest is in the text."
AUDIO_MATCH_WINDOW = 45.0
QUIET_LOG_PREFIXES = ("/api/conversations", "/api/audio/", "/api/chat", "/api/activity", "/api/transcribe")

CHANNEL_SOURCES = ("whatsapp", "telegram")
APP_SOURCE = "app"
APP_SESSION_TITLE = "LeQutis App"
APP_SESSION_FILE = ROOT / "var" / "app-session-id"
HERMES_BIN = "/root/.local/bin/hermes"
CHAT_CWD = ROOT / "var" / "chat-cwd"
MAX_CHAT_CHARS = 4000
MAX_CHAT_BODY = 8192
CHAT_TIMEOUT = 120
RATE_WINDOW = 600.0
RATE_MAX = 10
CHAT_LOCK = threading.Lock()
CHAT_IN_FLIGHT = [False]
CHAT_HITS: list[float] = []

# Voice input (orb microphone): loopback-only, capped, rate-limited, local STT.
STT_SOCK = "/run/lequtis-stt/stt.sock"
STT_DIR = ROOT / "var" / "stt"
MAX_AUDIO_BODY = 8 * 1024 * 1024
MAX_AUDIO_SECONDS = 120.0
MIN_AUDIO_SECONDS = 0.4
STT_TIMEOUT = 90
STT_RATE_MAX = 20
STT_LOCK = threading.Lock()
STT_IN_FLIGHT = [False]
STT_HITS: list[float] = []
FFPROBE = "/usr/bin/ffprobe"

# Activity feed (read-only).
DUBLIN = ZoneInfo("Europe/Dublin")
CRON_JOBS = Path("/root/.hermes/cron/jobs.json")
CRON_OUT = Path("/root/.hermes/cron/output")
IDEA_COUNTER = Path("/root/.hermes/lequtis-ideas/counter.json")
HERMES_LOGS = Path("/root/.hermes/logs")
PENDING_ROOT = Path("/root/.hermes/pending")


def read_status():
    try:
        with open(STATUS_JSON, "r") as f:
            data = json.load(f)
        return data, None
    except Exception as e:
        return None, str(e)


def query_db(sql, params=(), uri=DB_PATH):
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        cur = conn.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows, None
    except Exception as e:
        return None, str(e)


def query_hermes(sql, params=()):
    return query_db(sql, params, uri=HERMES_DB)


def platform_states():
    try:
        data = json.loads(HERMES_STATE.read_text())
    except Exception:
        return {}
    out = {}
    for name, info in (data.get("platforms") or {}).items():
        if not isinstance(info, dict):
            continue
        out[name] = {
            "state": info.get("state") or "unknown",
            "detail": (info.get("error_message") or "")[:160] or None,
            "updated_at": info.get("updated_at"),
            "needs_attention": bool(info.get("needs_attention")),
        }
    return out


def iso_from_ts(ts):
    if ts is None:
        return None
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(float(ts)))
    except Exception:
        return None


def message_text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, (int, float, bool)):
        return ""
    if not isinstance(content, str):
        return ""
    s = content.strip()
    if not s:
        return ""
    if s[:1] in "{[":
        try:
            obj = json.loads(s)
        except Exception:
            return s
        if isinstance(obj, str):
            return obj.strip()
        return ""
    return s


def speakable(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > SYNTH_CAP:
        cut = text[:SYNTH_CAP]
        m = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        if m > SYNTH_CAP // 2:
            cut = cut[:m + 1]
        else:
            cut = cut.rsplit(" ", 1)[0] + "."
        text = cut + SPOKEN_TAIL
    return text


def find_piper() -> str | None:
    if PIPER_BIN_CACHE[0] is not None:
        return PIPER_BIN_CACHE[0] or None
    env = Path("/root/.hermes/installs")
    candidates: list[Path] = []
    if env.is_dir():
        candidates = sorted(env.glob("*/environments/*/venv/bin/piper"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in candidates:
        if os.access(p, os.X_OK):
            PIPER_BIN_CACHE[0] = str(p)
            return str(p)
    PIPER_BIN_CACHE[0] = ""
    return None


def transcode_to_m4a(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp.m4a")
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-c:a", "aac", "-b:a", "64k", "-ac", "1",
        "-movflags", "+faststart",
        str(tmp),
    ]
    subprocess.run(cmd, check=True, timeout=60)
    tmp.replace(dest)


def synthesize_m4a(text: str, dest: Path) -> bool:
    """Write an AAC M4A via the shared Kokoro CLI. False if the CLI cannot."""
    if not (TTS_CLI.is_file() and os.access(TTS_CLI, os.X_OK)):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp.m4a")
    proc = subprocess.run(
        [str(TTS_CLI), "--text", text, "--output", str(tmp), "--format", "m4a"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
    )
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 64:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def synthesize_wav(text: str, wav: Path) -> None:
    """Synthesize WAV via the shared Kokoro service, then Piper."""
    wav.parent.mkdir(parents=True, exist_ok=True)
    if TTS_CLI.is_file() and os.access(TTS_CLI, os.X_OK):
        tmp = wav.with_suffix(".tmp.wav")
        proc = subprocess.run(
            [str(TTS_CLI), "--text", text, "--output", str(tmp), "--format", "wav"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=180,
        )
        if proc.returncode == 0 and tmp.is_file() and tmp.stat().st_size >= 44:
            tmp.replace(wav)
            return
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    piper_synth_wav(text, wav)


def piper_synth_wav(text: str, wav: Path) -> None:
    piper = find_piper()
    if not piper or not PIPER_MODEL.is_file():
        raise RuntimeError("tts_unavailable")
    wav.parent.mkdir(parents=True, exist_ok=True)
    tmp = wav.with_suffix(".tmp.wav")
    proc = subprocess.run(
        [
            piper, "-m", str(PIPER_MODEL), "-c", str(PIPER_CFG),
            "--length-scale", "1.08", "-f", str(tmp),
        ],
        input=text.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=90,
    )
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 44:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise RuntimeError("tts_failed")
    tmp.replace(wav)


def next_assistant_ts(session_id: str, after_ts: float):
    rows, err = query_hermes(
        "SELECT timestamp FROM messages "
        "WHERE session_id = ? AND role = 'assistant' "
        "AND (display_kind IS NULL OR display_kind = '') "
        "AND timestamp > ? AND content IS NOT NULL AND length(content) > 0 "
        "ORDER BY timestamp ASC LIMIT 1",
        (session_id, after_ts),
    )
    if err or not rows:
        return None
    return float(rows[0]["timestamp"])


def match_hermes_ogg(session_id: str, ts: float) -> Path | None:
    if not HERMES_AUDIO.is_dir():
        return None
    upper = ts + AUDIO_MATCH_WINDOW
    nxt = next_assistant_ts(session_id, ts)
    if nxt is not None:
        upper = min(upper, float(nxt))
    best = None
    best_dt = None
    try:
        for fn in os.listdir(HERMES_AUDIO):
            if not fn.endswith(".ogg"):
                continue
            if not re.fullmatch(r"aud_[a-zA-Z0-9]+\.ogg", fn):
                continue
            path = HERMES_AUDIO / fn
            try:
                mt = path.stat().st_mtime
            except OSError:
                continue
            if mt <= ts or mt > upper:
                continue
            dt = mt - ts
            if best_dt is None or dt < best_dt:
                best, best_dt = path, dt
    except OSError:
        return None
    return best


def audio_paths(msg_id: int):
    base = AUDIO_OUT / str(int(msg_id))
    return base.with_suffix(".m4a"), base.with_suffix(".src")


def ensure_message_audio(msg: dict) -> Path:
    msg_id = int(msg["id"])
    dest, src_note = audio_paths(msg_id)
    if dest.is_file() and dest.stat().st_size > 64:
        return dest
    text = speakable(message_text(msg.get("content")))
    if not text:
        raise RuntimeError("no_speakable_text")
    session_id = msg["session_id"]
    ts = float(msg["timestamp"])
    AUDIO_OUT.mkdir(parents=True, exist_ok=True)
    CHAT_CWD.mkdir(parents=True, exist_ok=True)
    with AUDIO_LOCK:
        if dest.is_file() and dest.stat().st_size > 64:
            return dest
        # Gateway auto-TTS lands in audio_cache only for WhatsApp/Telegram.
        # App/CLI turns must be synthesised, or a nearby cached clip can be
        # matched by timestamp and play the wrong voice.
        src = (msg.get("source") or "")
        matched = None
        if src in CHANNEL_SOURCES:
            matched = match_hermes_ogg(session_id, ts)
        work = AUDIO_OUT / f".work-{msg_id}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            if matched is not None:
                transcode_to_m4a(matched, dest)
                src_note.write_text("cache:" + matched.name + "\n")
            else:
                if not synthesize_m4a(text, dest):
                    wav = work / "speech.wav"
                    synthesize_wav(text, wav)
                    transcode_to_m4a(wav, dest)
                src_note.write_text("synth:" + AUDIO_GEN + ":" + hashlib.sha256(text.encode()).hexdigest()[:16] + "\n")
        finally:
            for p in work.glob("*"):
                try:
                    p.unlink()
                except OSError:
                    pass
            try:
                work.rmdir()
            except OSError:
                pass
    return dest



def allowed_session_row(row) -> bool:
    if not row:
        return False
    src = row["source"]
    if src in CHANNEL_SOURCES:
        return True
    title = (row.get("title") or "").strip()
    if title == APP_SESSION_TITLE and src not in ("whatsapp", "telegram"):
        return True
    return False


def read_stored_app_session_id() -> str | None:
    try:
        sid = APP_SESSION_FILE.read_text().strip()
    except OSError:
        return None
    if sid and SESSION_ID_RE.fullmatch(sid):
        return sid
    return None


def store_app_session_id(session_id: str) -> None:
    if not SESSION_ID_RE.fullmatch(session_id):
        return
    APP_SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = APP_SESSION_FILE.with_suffix(".tmp")
    tmp.write_text(session_id + "\n")
    tmp.replace(APP_SESSION_FILE)


def session_latest_counts(session_id: str) -> dict:
    counts, _ = query_hermes(
        "SELECT "
        "COALESCE(MAX(CASE WHEN role IN ('user','assistant') THEN id END), 0) AS latest_id, "
        "COALESCE(MAX(CASE WHEN role = 'assistant' AND (display_kind IS NULL OR display_kind = '') "
        "AND content IS NOT NULL AND length(content) > 0 THEN id END), 0) AS latest_assistant_id "
        "FROM messages WHERE session_id = ?",
        (session_id,),
    )
    return (counts or [{}])[0]


def find_app_session():
    sid = read_stored_app_session_id()
    if sid:
        rows, err = query_hermes(
            "SELECT id, source, display_name, title, message_count, "
            "last_activity_at, started_at, ended_at, archived "
            "FROM sessions WHERE id = ? LIMIT 1",
            (sid,),
        )
        if not err and rows and allowed_session_row(rows[0]):
            return rows[0]
    rows, err = query_hermes(
        "SELECT id, source, display_name, title, message_count, "
        "last_activity_at, started_at, ended_at, archived "
        "FROM sessions WHERE title = ? "
        "AND source NOT IN ('whatsapp', 'telegram') "
        "AND (archived IS NULL OR archived = 0) "
        "ORDER BY COALESCE(last_activity_at, started_at) DESC LIMIT 1",
        (APP_SESSION_TITLE,),
    )
    if err or not rows:
        return None
    store_app_session_id(rows[0]["id"])
    return rows[0]


def app_conversation():
    r = find_app_session()
    st = {"state": "ready", "detail": None, "updated_at": None, "needs_attention": False}
    if not r:
        return {
            "id": None,
            "platform": APP_SOURCE,
            "name": "App",
            "title": APP_SESSION_TITLE,
            "message_count": 0,
            "last_activity": None,
            "open": True,
            "latest_id": 0,
            "latest_assistant_id": 0,
            "connection": st,
        }
    latest = session_latest_counts(r["id"])
    return {
        "id": r["id"],
        "platform": APP_SOURCE,
        "name": None,
        "title": (r["title"] or APP_SESSION_TITLE)[:80],
        "message_count": r["message_count"] or 0,
        "last_activity": iso_from_ts(r["last_activity_at"] or r["started_at"]),
        "open": True,
        "latest_id": latest.get("latest_id") or 0,
        "latest_assistant_id": latest.get("latest_assistant_id") or 0,
        "connection": st,
    }


def chat_rate_ok(now: float) -> bool:
    CHAT_HITS[:] = [t for t in CHAT_HITS if now - t < RATE_WINDOW]
    return len(CHAT_HITS) < RATE_MAX


def latest_turn(session_id: str, after_id: int = 0):
    rows, err = query_hermes(
        "SELECT id, role, content, timestamp, display_kind "
        "FROM messages WHERE session_id = ? AND id > ? "
        "AND role IN ('user', 'assistant') "
        "AND (display_kind IS NULL OR display_kind IN ('', 'steer', 'failed_turn')) "
        "ORDER BY id ASC",
        (session_id, after_id),
    )
    if err:
        return None, err
    user_id = assistant_id = None
    reply = ""
    failed = False
    for r in rows or []:
        if r["role"] == "user" and user_id is None:
            user_id = r["id"]
        if r["role"] == "assistant":
            text = message_text(r["content"])
            kind = r["display_kind"] or ""
            if kind == "failed_turn":
                assistant_id = r["id"]
                failed = True
                reply = text
            elif text:
                assistant_id = r["id"]
                reply = text
                failed = False
    return {
        "user_id": user_id,
        "assistant_id": assistant_id,
        "reply": reply,
        "failed": failed,
    }, None


def run_app_chat(text: str) -> dict:
    CHAT_CWD.mkdir(parents=True, exist_ok=True)
    prev = find_app_session()
    prev_id = prev["id"] if prev else None
    prev_latest = 0
    if prev_id:
        prev_latest = int(session_latest_counts(prev_id).get("latest_id") or 0)
    qfile = CHAT_CWD / (".prompt-%s.txt" % os.getpid())
    qfile.write_text(text, encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = "/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    env["HOME"] = "/root"
    env["HERMES_ACCEPT_HOOKS"] = "1"
    cmd = [
        HERMES_BIN, "chat",
        "--oneshot",
        "--query-file", str(qfile),
        "--continue", APP_SESSION_TITLE,
        "--create-if-missing",
        "--format", "text",
        "--no-restore-cwd",
        "--in", str(CHAT_CWD),
    ]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=CHAT_TIMEOUT,
            env=env,
            cwd=str(CHAT_CWD),
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("chat_timeout") from e
    finally:
        try:
            qfile.unlink(missing_ok=True)
        except TypeError:
            if qfile.exists():
                qfile.unlink()
        except OSError:
            pass
    session = find_app_session()
    if session:
        store_app_session_id(session["id"])
    stdout = (proc.stdout or b"").decode("utf-8", "replace").strip()
    if proc.returncode != 0 and not session:
        raise RuntimeError("hermes_failed")
    after_id = prev_latest if (session and prev_id and session["id"] == prev_id) else 0
    turn, err = latest_turn(session["id"], after_id) if session else ({}, None)
    if err:
        raise RuntimeError("chat_read_failed")
    turn = turn or {}
    reply = turn.get("reply") or stdout
    if proc.returncode != 0 and not reply:
        raise RuntimeError("hermes_failed")
    return {
        "ok": not turn.get("failed"),
        "session_id": session["id"] if session else None,
        "user_id": turn.get("user_id"),
        "assistant_id": turn.get("assistant_id"),
        "reply": reply,
        "failed": bool(turn.get("failed") or (proc.returncode != 0 and not reply)),
    }


def list_conversations():
    rows, err = query_hermes(
        "SELECT id, source, display_name, title, message_count, "
        "last_activity_at, started_at, ended_at, archived "
        "FROM sessions WHERE source IN ('whatsapp', 'telegram') "
        "AND (archived IS NULL OR archived = 0) "
        "ORDER BY COALESCE(last_activity_at, started_at) DESC"
    )
    if err:
        return None, err
    states = platform_states()
    picked = {}
    for r in rows:
        src = r["source"]
        if src in picked:
            continue
        picked[src] = r
    out = [app_conversation()]
    for src in CHANNEL_SOURCES:
        r = picked.get(src)
        if not r:
            st = states.get(src) or {"state": "unknown"}
            out.append({
                "id": None,
                "platform": src,
                "name": None,
                "title": None,
                "message_count": 0,
                "last_activity": None,
                "open": False,
                "connection": st,
            })
            continue
        counts, _ = query_hermes(
            "SELECT "
            "COALESCE(MAX(CASE WHEN role IN ('user','assistant') THEN id END), 0) AS latest_id, "
            "COALESCE(MAX(CASE WHEN role = 'assistant' AND (display_kind IS NULL OR display_kind = '') "
            "AND content IS NOT NULL AND length(content) > 0 THEN id END), 0) AS latest_assistant_id "
            "FROM messages WHERE session_id = ?",
            (r["id"],),
        )
        latest = (counts or [{}])[0]
        st = states.get(src) or {"state": "unknown"}
        out.append({
            "id": r["id"],
            "platform": src,
            "name": r["display_name"],
            "title": (r["title"] or "")[:80] or None,
            "message_count": r["message_count"] or 0,
            "last_activity": iso_from_ts(r["last_activity_at"] or r["started_at"]),
            "open": r["ended_at"] is None,
            "latest_id": latest.get("latest_id") or 0,
            "latest_assistant_id": latest.get("latest_assistant_id") or 0,
            "connection": st,
        })
    return {"conversations": out, "count": len(out)}, None


def list_messages(session_id: str, after: int | None, before: int | None, limit: int):
    sess, err = query_hermes(
        "SELECT id, source, title FROM sessions WHERE id = ? LIMIT 1",
        (session_id,),
    )
    if err:
        return None, err
    if not sess or not allowed_session_row(sess[0]):
        return None, "not_found"
    source = sess[0]["source"]
    if source not in CHANNEL_SOURCES:
        source = APP_SOURCE
    where = [
        "session_id = ?",
        "role IN ('user', 'assistant')",
        "(display_kind IS NULL OR display_kind IN ('', 'steer', 'failed_turn'))",
    ]
    params: list = [session_id]
    if after:
        where.append("id > ?")
        params.append(after)
    if before:
        where.append("id < ?")
        params.append(before)
    sql = (
        "SELECT id, session_id, role, content, timestamp, display_kind "
        "FROM messages WHERE " + " AND ".join(where) + " "
        "ORDER BY id " + ("ASC" if after and not before else "DESC") + " LIMIT ?"
    )
    params.append(limit * 3)  # over-fetch to skip empty assistant rows
    rows, err = query_hermes(sql, tuple(params))
    if err:
        return None, err
    items = []
    for r in rows or []:
        kind = r["display_kind"] or None
        text = message_text(r["content"])
        if r["role"] == "assistant" and not text and kind != "failed_turn":
            continue
        items.append({
            "id": r["id"],
            "role": r["role"],
            "kind": kind,
            "text": text,
            "ts": iso_from_ts(r["timestamp"]),
            "has_audio": r["role"] == "assistant" and bool(speakable(text)) and kind != "failed_turn",
        })
        if len(items) >= limit:
            break
    if not after or before:
        items.reverse()
    ids = [m["id"] for m in items]
    return {
        "session_id": session_id,
        "platform": source,
        "messages": items,
        "count": len(items),
        "oldest_id": ids[0] if ids else None,
        "latest_id": ids[-1] if ids else None,
    }, None


def load_message_for_audio(msg_id: int):
    rows, err = query_hermes(
        "SELECT m.id, m.session_id, m.role, m.content, m.timestamp, m.display_kind, s.source, s.title "
        "FROM messages m JOIN sessions s ON s.id = m.session_id "
        "WHERE m.id = ? LIMIT 1",
        (msg_id,),
    )
    if err:
        return None, err
    if not rows or not allowed_session_row(rows[0]):
        return None, "not_found"
    return rows[0], None


# ---------- voice input ----------

def stt_rate_ok(now: float) -> bool:
    STT_HITS[:] = [t for t in STT_HITS if now - t < RATE_WINDOW]
    return len(STT_HITS) < STT_RATE_MAX


def _sock_call(path: str, obj: dict, timeout: float) -> dict:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(path)
    try:
        d = json.dumps(obj).encode()
        s.sendall(struct.pack("!I", len(d)) + d)
        h = b""
        while len(h) < 4:
            c = s.recv(4 - len(h))
            if not c:
                raise ConnectionError("closed")
            h += c
        (n,) = struct.unpack("!I", h)
        b = b""
        while len(b) < n:
            c = s.recv(n - len(b))
            if not c:
                raise ConnectionError("closed")
            b += c
        return json.loads(b)
    finally:
        s.close()


def audio_seconds(path: Path) -> float | None:
    try:
        out = subprocess.run(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        ).stdout.decode().strip()
        return float(out)
    except Exception:
        return None


def transcribe_upload(raw: bytes) -> dict:
    STT_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(STT_DIR, 0o700)
    tag = "%d-%d" % (int(time.time() * 1000), os.getpid())
    src = STT_DIR / ("in-%s.bin" % tag)
    wav = STT_DIR / ("in-%s.wav" % tag)
    try:
        src.write_bytes(raw)
        proc = subprocess.run(
            [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
             "-t", str(MAX_AUDIO_SECONDS + 1), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
        )
        if proc.returncode != 0 or not wav.is_file() or wav.stat().st_size < 1000:
            raise RuntimeError("undecodable_audio")
        secs = audio_seconds(wav)
        if secs is None:
            raise RuntimeError("undecodable_audio")
        if secs > MAX_AUDIO_SECONDS:
            raise RuntimeError("audio_too_long")
        if secs < MIN_AUDIO_SECONDS:
            raise RuntimeError("audio_too_short")
        res = _sock_call(STT_SOCK, {"cmd": "transcribe", "path": str(wav)}, STT_TIMEOUT)
        if not res.get("ok"):
            raise RuntimeError("stt_failed")
        return {"text": (res.get("text") or "").strip(), "seconds": round(secs, 2), "wall": res.get("wall")}
    finally:
        for p in (src, wav):
            try:
                p.unlink()
            except OSError:
                pass


# ---------- activity feed ----------

_REDACTIONS = [
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<ip>"),
    (re.compile(r"\S+@(?:lid|s\.whatsapp\.net|c\.us)\b"), "<id>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "<email>"),
    (re.compile(r"(?i)(bearer|token|key|secret|password|authorization)([\"'=: ]+)\S+"), r"\1\2<redacted>"),
    (re.compile(r"\b(?:sk|pk|gsk|xai|nvapi|hf|ghp|gho|AIza)[-_A-Za-z0-9]{12,}"), "<redacted>"),
    (re.compile(r"\b[A-Za-z0-9_\-]{32,}\b"), "<redacted>"),
    (re.compile(r"\+?\d[\d ]{8,}\d"), "<number>"),
]


def scrub(text: str, limit: int = 220) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    for rx, sub in _REDACTIONS:
        t = rx.sub(sub, t)
    return t[:limit] + ("…" if len(t) > limit else "")


def dublin_iso(dt: datetime) -> str:
    return dt.astimezone(DUBLIN).isoformat(timespec="seconds")


def _parse_iso(value) -> str | None:
    if not value:
        return None
    try:
        return dublin_iso(datetime.fromisoformat(str(value).replace("Z", "+00:00")))
    except Exception:
        return None


def _doc_summary(doc: str) -> tuple[str, str]:
    """(status, excerpt) for a cron output doc."""
    m = re.search(r"\*\*Status:\*\* ([^\n]+)", doc)
    status = m.group(1).strip() if m else ""
    resp = doc.rpartition("## Response")[2].strip() if "## Response" in doc else ""
    if not status:
        if not resp:
            status = "no reply"
        elif re.fullmatch(r"\[?(SILENT|NO_REPLY|NO REPLY)\]?", resp.strip(), re.I):
            status = "silent (nothing worth sending)"
        else:
            status = "sent"
    elif status.startswith("silent") or status.startswith("no_change"):
        resp = ""
    return status, resp


def cron_activity(limit_per_job: int = 8):
    jobs = []
    items = []
    try:
        raw = json.loads(CRON_JOBS.read_text()).get("jobs") or []
    except Exception:
        raw = []
    for j in raw:
        jid = str(j.get("id") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", jid):
            continue
        name = scrub(j.get("name") or jid, 80)
        kind = "idea" if name.startswith("LeQutis idea") else ("briefing" if "briefing" in name.lower() else (
            "watchdog" if "watchdog" in name.lower() else "cron"))
        jobs.append({
            "id": jid, "name": name, "kind": kind,
            "schedule": scrub(j.get("schedule_display") or "", 40),
            "enabled": bool(j.get("enabled")), "state": scrub(j.get("state") or "", 20),
            "next_run": _parse_iso(j.get("next_run_at")),
            "last_run": _parse_iso(j.get("last_run_at")),
            "last_status": scrub(j.get("last_status") or "", 40) or None,
            "last_error": scrub(j.get("last_error") or j.get("last_delivery_error") or "", 160) or None,
        })
        d = CRON_OUT / jid
        if not d.is_dir():
            continue
        try:
            docs = sorted(d.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit_per_job]
        except OSError:
            docs = []
        for f in docs:
            try:
                doc = f.read_text(errors="replace")
                mt = datetime.fromtimestamp(f.stat().st_mtime, DUBLIN)
            except OSError:
                continue
            status, resp = _doc_summary(doc)
            ok = not re.search(r"fail|error|blocked", status, re.I)
            items.append({
                "ts": dublin_iso(mt), "type": kind, "title": name,
                "status": scrub(status, 60), "ok": ok,
                "text": scrub(resp, 400) if resp else None,
            })
    return jobs, items


def gateway_activity(max_lines: int = 12):
    items = []
    path = HERMES_LOGS / "gateway.log"
    rx = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ \w+ gateway\.run: ✓ (telegram|whatsapp) (connected|disconnected)")
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 400_000))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    for line in reversed(lines):
        m = rx.match(line)
        if not m:
            continue
        ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        items.append({"ts": dublin_iso(ts), "type": "gateway",
                      "title": m.group(2).capitalize() + " " + m.group(3),
                      "status": m.group(3), "ok": m.group(3) == "connected", "text": None})
        if len(items) >= max_lines:
            break
    return items


def error_activity(max_items: int = 10):
    items = []
    path = HERMES_LOGS / "errors.log"
    rx = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ (ERROR|WARNING|CRITICAL) (?:\[[^\]]*\] )?([\w.]+): (.*)$")
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 300_000))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    seen = set()
    for line in reversed(lines):
        m = rx.match(line)
        if not m:
            continue
        if m.group(2) == "WARNING" and not re.search(r"(?i)fail|error|timed out|timeout|denied|exhausted|unreachable", m.group(4)):
            continue
        msg = scrub(m.group(4), 180)
        key = (m.group(3), msg[:60])
        if key in seen:
            continue
        seen.add(key)
        ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        items.append({"ts": dublin_iso(ts), "type": "error",
                      "title": m.group(2).lower() + " · " + m.group(3).split(".")[-1],
                      "status": m.group(2).lower(), "ok": False, "text": msg})
        if len(items) >= max_items:
            break
    return items


def proposals_activity():
    out = {}
    for sub in ("skills", "memory"):
        d = PENDING_ROOT / sub
        names = []
        try:
            if d.is_dir():
                names = sorted(p.name for p in d.iterdir() if not p.name.startswith("."))
        except OSError:
            names = []
        out[sub] = {"count": len(names), "items": [scrub(n, 80) for n in names[:10]]}
    return out


def build_activity():
    jobs, cron_items = cron_activity()
    pending, _ = query_db(
        "SELECT title, created FROM agenda WHERE status = 'awaiting_approval' ORDER BY created DESC LIMIT 20")
    pending = pending or []
    try:
        counter = json.loads(IDEA_COUNTER.read_text())
    except Exception:
        counter = {}
    today = datetime.now(DUBLIN).date().isoformat()
    sent_today = sum(1 for it in cron_items if it["type"] == "idea" and it["status"] == "sent"
                     and it["ts"][:10] == today)
    items = cron_items + gateway_activity() + error_activity()
    for p in pending:
        items.append({"ts": _parse_iso(p.get("created")) or "", "type": "approval",
                      "title": "Awaiting your approval", "status": "pending", "ok": True,
                      "text": scrub(p.get("title"), 160)})
    items.sort(key=lambda r: r.get("ts") or "", reverse=True)
    states = platform_states()
    return {
        "now": dublin_iso(datetime.now(DUBLIN)),
        "timezone": "Europe/Dublin",
        "jobs": jobs,
        "ideas": {"sent_today": sent_today, "cap": 5, "quiet_hours": "03:00-11:00",
                  "last_decision": scrub(counter.get("last_decision") or "", 40) or None,
                  "last_check": _parse_iso(counter.get("last_check"))},
        "pending_approvals": len(pending),
        "proposals": proposals_activity(),
        "platforms": {k: {"state": v.get("state"), "updated_at": _parse_iso(v.get("updated_at"))}
                      for k, v in states.items() if k in CHANNEL_SOURCES},
        "items": items[:80],
    }


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if not self.path.startswith("/api/audio/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/status":
            self.handle_status()
        elif path == "/api/collective":
            try:
                result = subprocess.run(
                    [sys.executable, "/opt/lequtis-mcp/collective.py", "inventory"],
                    capture_output=True, text=True, timeout=60, check=True)
                self.send_json(200, json.loads(result.stdout))
            except (OSError, ValueError, subprocess.SubprocessError):
                self.send_json(503, {"error": "collective_unavailable"})
        elif path == "/api/pending":
            self.handle_pending()
        elif path == "/api/events":
            self.handle_events(parsed.query)
        elif path == "/api/conversations":
            self.handle_conversations()
        elif path.startswith("/api/conversations/") and path.endswith("/messages"):
            self.handle_messages(path, parsed.query)
        elif path.startswith("/api/audio/"):
            self.handle_audio(path)
        elif path == "/api/activity":
            self.handle_activity()
        elif path == "/" or path == "/index.html":
            self.path = "/index.html"
            super().do_GET()
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/chat":
            self.handle_chat()
            return
        if parsed.path == "/api/transcribe":
            self.handle_transcribe()
            return
        self.send_error(405, "Method Not Allowed")

    def do_PUT(self):
        self.send_error(405, "Method Not Allowed")

    def do_PATCH(self):
        self.send_error(405, "Method Not Allowed")

    def do_DELETE(self):
        self.send_error(405, "Method Not Allowed")


    def handle_chat(self):
        if self.client_address and self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_json(403, {"error": "forbidden"})
            return
        length = self.headers.get("Content-Length")
        try:
            n = int(length or "0")
        except ValueError:
            self.send_json(400, {"error": "bad_length"})
            return
        if n <= 0 or n > MAX_CHAT_BODY:
            self.send_json(413, {"error": "payload_too_large"})
            return
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in ("application/json", "text/json"):
            self.send_json(415, {"error": "unsupported_media_type"})
            return
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self.send_json(400, {"error": "invalid_json"})
            return
        if not isinstance(body, dict):
            self.send_json(400, {"error": "invalid_json"})
            return
        text = body.get("text")
        if not isinstance(text, str):
            self.send_json(400, {"error": "missing_text"})
            return
        text = text.strip()
        if not text:
            self.send_json(400, {"error": "empty_text"})
            return
        if len(text) > MAX_CHAT_CHARS:
            self.send_json(413, {"error": "text_too_long", "max": MAX_CHAT_CHARS})
            return
        now = time.time()
        with CHAT_LOCK:
            if CHAT_IN_FLIGHT[0]:
                self.send_json(409, {"error": "busy"})
                return
            if not chat_rate_ok(now):
                self.send_json(429, {"error": "rate_limited"})
                return
            CHAT_IN_FLIGHT[0] = True
            CHAT_HITS.append(now)
        try:
            result = run_app_chat(text)
        except RuntimeError as e:
            code = str(e)
            if code == "chat_timeout":
                self.send_json(504, {"error": "chat_timeout"})
            else:
                self.send_json(502, {"error": "chat_failed", "detail": code})
            return
        except Exception:
            self.send_json(502, {"error": "chat_failed"})
            return
        finally:
            with CHAT_LOCK:
                CHAT_IN_FLIGHT[0] = False
        self.send_json(200, {
            "ok": bool(result.get("ok")),
            "platform": APP_SOURCE,
            "session_id": result.get("session_id"),
            "user_id": result.get("user_id"),
            "assistant_id": result.get("assistant_id"),
            "reply": result.get("reply") or "",
            "failed": bool(result.get("failed")),
        })

    def handle_activity(self):
        try:
            self.send_json(200, build_activity())
        except Exception as e:
            self.send_json(500, {"error": "activity_failed", "detail": scrub(str(e), 120)})

    def handle_transcribe(self):
        if self.client_address and self.client_address[0] not in ("127.0.0.1", "::1"):
            self.send_json(403, {"error": "forbidden"})
            return
        try:
            n = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self.send_json(400, {"error": "bad_length"})
            return
        if n <= 0:
            self.send_json(400, {"error": "empty_audio"})
            return
        if n > MAX_AUDIO_BODY:
            self.send_json(413, {"error": "audio_too_large", "max_bytes": MAX_AUDIO_BODY})
            return
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if not (ctype.startswith("audio/") or ctype in ("video/mp4", "video/webm", "application/octet-stream")):
            self.send_json(415, {"error": "unsupported_media_type"})
            return
        raw = self.rfile.read(n)
        now = time.time()
        with STT_LOCK:
            if STT_IN_FLIGHT[0]:
                self.send_json(409, {"error": "busy"})
                return
            if not stt_rate_ok(now):
                self.send_json(429, {"error": "rate_limited"})
                return
            STT_IN_FLIGHT[0] = True
            STT_HITS.append(now)
        try:
            res = transcribe_upload(raw)
        except RuntimeError as e:
            code = str(e)
            status = {"audio_too_long": 413, "audio_too_short": 422, "undecodable_audio": 415}.get(code, 502)
            self.send_json(status, {"error": code})
            return
        except Exception:
            self.send_json(502, {"error": "stt_unavailable"})
            return
        finally:
            with STT_LOCK:
                STT_IN_FLIGHT[0] = False
        if not res.get("text"):
            self.send_json(422, {"error": "no_speech", "seconds": res.get("seconds")})
            return
        self.send_json(200, {"ok": True, **res})

    def handle_status(self):
        data, err = read_status()
        if err:
            self.send_json(500, {"error": "status_read_failed", "detail": err})
        else:
            self.send_json(200, data)

    def handle_pending(self):
        rows, err = query_db(
            "SELECT id, title, status, created, priority FROM agenda "
            "WHERE status = 'awaiting_approval' ORDER BY created DESC"
        )
        if err:
            self.send_json(500, {"error": "db_read_failed", "detail": err})
        else:
            self.send_json(200, {"pending": rows, "count": len(rows)})

    def handle_events(self, query):
        params = parse_qs(query)
        limit = min(int(params.get("limit", ["20"])[0]), 100)
        rows, err = query_db(
            "SELECT seq, ts, event_type, payload FROM events ORDER BY seq DESC LIMIT ?",
            (limit,),
        )
        if err:
            self.send_json(500, {"error": "db_read_failed", "detail": err})
        else:
            for r in rows:
                try:
                    payload = json.loads(r["payload"])
                    r["payload_summary"] = json.dumps(payload)[:200]
                except Exception:
                    r["payload_summary"] = r["payload"][:200]
            self.send_json(200, {"events": rows, "count": len(rows)})

    def handle_conversations(self):
        data, err = list_conversations()
        if err:
            self.send_json(500, {"error": "conversations_read_failed", "detail": err})
        else:
            self.send_json(200, data)

    def handle_messages(self, path, query):
        mid = path[len("/api/conversations/"):-len("/messages")]
        mid = unquote(mid)
        if not SESSION_ID_RE.fullmatch(mid):
            self.send_json(400, {"error": "bad_session_id"})
            return
        params = parse_qs(query)
        try:
            limit = min(max(int(params.get("limit", ["40"])[0]), 1), 100)
        except ValueError:
            limit = 40
        after = before = None
        try:
            if params.get("after"):
                after = int(params["after"][0])
            if params.get("before"):
                before = int(params["before"][0])
        except ValueError:
            self.send_json(400, {"error": "bad_cursor"})
            return
        data, err = list_messages(mid, after, before, limit)
        if err == "not_found":
            self.send_json(404, {"error": "session_not_found"})
        elif err:
            self.send_json(500, {"error": "messages_read_failed", "detail": err})
        else:
            self.send_json(200, data)

    def handle_audio(self, path):
        raw = path[len("/api/audio/"):]
        raw = unquote(raw).strip("/")
        if not re.fullmatch(r"[0-9]{1,12}", raw):
            self.send_json(400, {"error": "bad_audio_id"})
            return
        msg, err = load_message_for_audio(int(raw))
        if err == "not_found":
            self.send_json(404, {"error": "not_found"})
            return
        if err:
            self.send_json(500, {"error": "audio_lookup_failed", "detail": err})
            return
        if msg["role"] != "assistant" or (msg["display_kind"] or "") == "failed_turn":
            self.send_json(404, {"error": "no_audio"})
            return
        try:
            dest = ensure_message_audio(msg)
        except RuntimeError as e:
            code = str(e)
            status = 503 if "tts" in code or "piper" in code or "unavailable" in code else 404
            self.send_json(status, {"error": "audio_unavailable", "detail": code})
            return
        except subprocess.CalledProcessError:
            self.send_json(503, {"error": "audio_unavailable", "detail": "transcode_failed"})
            return
        except Exception:
            self.send_json(503, {"error": "audio_unavailable"})
            return
        try:
            data = dest.read_bytes()
        except OSError as e:
            self.send_json(500, {"error": "audio_read_failed", "detail": str(e)})
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/mp4")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("Content-Disposition", "inline; filename=\"%s.m4a\"" % raw)
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, obj):
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        try:
            msg = fmt % args
        except Exception:
            msg = fmt
        if any(pref in msg for pref in QUIET_LOG_PREFIXES):
            return
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), msg))


def main():
    AUDIO_OUT.mkdir(parents=True, exist_ok=True)
    CHAT_CWD.mkdir(parents=True, exist_ok=True)
    os.chdir(STATIC)
    with http.server.ThreadingHTTPServer((HOST, PORT), Handler) as httpd:
        print(f"LeQutis App listening on http://{HOST}:{PORT}", file=sys.stderr)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
