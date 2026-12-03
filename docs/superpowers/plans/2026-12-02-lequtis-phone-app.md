# LeQutis Phone App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A free, private, read-only iPhone PWA (Today, Memory, Evidence, Status) served from the A71 in Termux.

**Architecture:** A stdlib-only Python HTTP server in `app/` reads a read-only snapshot of the kernel SQLite DB and serves JSON plus a vanilla HTML/CSS/JS PWA. It never imports kernel code that writes (`search_knowledge`, `init`, `event` all write) and never opens the live DB for writing.

**Tech Stack:** Python 3 stdlib (`http.server`, `sqlite3`, `hashlib.scrypt`, `hmac`, `unittest`), vanilla JS, service worker. Node Playwright (pre-installed in the cloud box) for screenshot evidence only.

**Spec:** `docs/superpowers/specs/2026-12-02-lequtis-phone-app-design.md`

## Global Constraints

- Stdlib Python only; no pip installs, no JS build step (runs in Termux, no Mac).
- Read-only: no code path may write to the kernel DB, `state/`, or call `core/lequtis.py` functions that write.
- DB path comes from `LEQUTIS_DB` (default `state/lequtis.db`), same as the kernel.
- Personal data never committed or published; PIN hash file lives outside the repo (`LEQUTIS_APP_PIN_FILE`, default `~/.lequtis-app/pin`).
- Bind to a private interface only; refuse `0.0.0.0` unless `--allow-any` is passed.
- Tests are `unittest` in `tests/test_app_*.py`, using throwaway DBs created via `python3 core/lequtis.py init` with `LEQUTIS_DB` set (same pattern as `tests/test_idempotency.py`).
- No functionality claim without a test or screenshot as evidence (Decision 8).

## Review Focus

1. Empty or never-initialised DB (no tables): endpoints return empty lists and a clear "no kernel state yet" status, never a 500.
2. Search text containing `%`, `_` or quotes: treated literally, not as wildcards.
3. Uncheckpointed WAL: rows the kernel just wrote still appear (snapshot copies `-wal`/`-shm`).
4. Wrong or repeated wrong PIN: locks out after 5 failures per 5 minutes; no PIN on disk means the server refuses to start.
5. Static path traversal (`/static/../../etc/passwd`) and oversized memory content: traversal returns 404; content is truncated to 2,000 chars in list views.

---

### Task 1: Read-only store

**Files:**
- Create: `app/__init__.py`, `app/store.py`
- Test: `tests/test_app_store.py`

**Interfaces:**
- Produces: `snapshot(db_path: Path) -> ContextManager[sqlite3.Connection | None]` (copies DB + `-wal`/`-shm` to a temp dir, opens `mode=ro` with `query_only`; yields `None` if the file is missing);
  `today(conn, gates_path: Path) -> dict` → `{"agenda": [rows], "gates": [gate dicts], "next_action": row | None}`;
  `memory_search(conn, q: str, limit: int = 20) -> list[dict]` (literal substring, `ESCAPE '\'`);
  `evidence(conn, limit: int = 50) -> dict` → `{"events": [...], "chain": {"ok": bool, "count": int, "tip"?: str, "broken_at"?: int}}` (same sha256 formula as `verify_event_chain`: `prev|ts|type|payload`);
  `status(conn) -> dict` → counts, last heartbeat `ts`, last `loop_runs` row, `initialised: bool`.

- [ ] **Step 1: Write failing tests** in `tests/test_app_store.py`: `test_missing_db_yields_none`, `test_empty_uninitialised_db_is_not_an_error` (`today`/`status` on a DB with no tables return empty + `initialised False`), `test_agenda_ordered_by_priority_desc`, `test_memory_search_treats_percent_literally` (memory containing `100%` found by `100%`, not matched by `1%`), `test_snapshot_sees_uncheckpointed_wal_rows` (write a row via the CLI `goal`, do not checkpoint, assert visible), `test_chain_ok_on_fresh_db_and_detects_tamper` (UPDATE an event payload in the throwaway DB, expect `ok False` with `broken_at`), `test_snapshot_never_modifies_original` (sha256 of DB file unchanged).
- [ ] **Step 2: Run** `python3 -m unittest tests.test_app_store -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `app/store.py` per Interfaces. Reuse the kernel's snapshot idea (copy then `mode=ro`), but do not import `core.lequtis`.
- [ ] **Step 4: Run** the same command. Expected: all PASS.
- [ ] **Step 5: Commit** `git add app tests/test_app_store.py && git commit -m "feat(app): read-only snapshot store"`.

### Task 2: PIN auth

**Files:**
- Create: `app/auth.py`
- Test: `tests/test_app_auth.py`

**Interfaces:**
- Produces: `set_pin(path: Path, pin: str) -> None` (scrypt hash + random salt, file mode 0600, pin must be 6+ digits);
  `class Auth: __init__(pin_file: Path, secret: bytes | None = None)` raising `FileNotFoundError` if no pin file;
  `Auth.login(pin: str, client: str, now: float) -> str | None` (returns signed token valid 12 h; `None` on wrong PIN; 5 failures per `client` in 300 s then `None` for all PINs until the window passes);
  `Auth.check(token: str, now: float) -> bool` (constant-time HMAC compare, expiry enforced).

- [ ] **Step 1: Write failing tests**: `test_login_ok_and_token_checks`, `test_wrong_pin_returns_none`, `test_lockout_after_five_failures_even_with_correct_pin`, `test_lockout_expires_after_300s`, `test_token_expires_after_12h`, `test_tampered_token_rejected`, `test_missing_pin_file_raises`, `test_short_pin_rejected`, `test_pin_file_mode_0600`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_app_auth -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `app/auth.py`; token is `base64(expiry|hmac_sha256(secret, expiry))`; secret random per process unless passed.
- [ ] **Step 4: Run**. Expected: PASS.
- [ ] **Step 5: Commit** `feat(app): PIN auth with lockout`.

### Task 3: HTTP server

**Files:**
- Create: `app/server.py`
- Test: `tests/test_app_server.py`

**Interfaces:**
- Consumes: `store.*` and `Auth` from Tasks 1–2.
- Produces: `make_server(host: str, port: int, db_path: Path, gates_path: Path, pin_file: Path, static_dir: Path, allow_any: bool = False) -> http.server.ThreadingHTTPServer` (raises `ValueError` for `0.0.0.0` / `::` without `allow_any`); CLI `python3 -m app.server --host H --port P [--allow-any]`.
  Endpoints (JSON, `Cache-Control: no-store`): `POST /api/login {pin}` → `{token}` | 401 | 429; `GET /api/today`, `/api/memory?q=`, `/api/evidence`, `/api/status` all require `Authorization: Bearer <token>` (401 otherwise); `GET /` and `/static/*` need no token (they carry no data). Responses send `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'self'`.

- [ ] **Step 1: Write failing tests** (server on port 0 in a thread, throwaway DB from CLI `init`): `test_api_requires_token`, `test_login_then_today_ok`, `test_wrong_pin_401_then_429_after_five`, `test_memory_query_literal_percent`, `test_missing_q_returns_empty_list`, `test_static_traversal_is_404` (`/static/../../etc/passwd` and `%2e%2e`), `test_refuses_wildcard_bind_without_flag`, `test_server_refuses_to_start_without_pin_file`, `test_long_memory_truncated_to_2000_chars`, `test_uninitialised_db_endpoints_200_empty`, `test_readonly_db_unchanged_after_requests` (DB sha256 before/after).
- [ ] **Step 2: Run** `python3 -m unittest tests.test_app_server -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `app/server.py` with `http.server`; resolve static paths with `Path.resolve()` and require them inside `static_dir`.
- [ ] **Step 4: Run**. Expected: PASS.
- [ ] **Step 5: Commit** `feat(app): read-only JSON API server`.

### Task 4: PWA front end

**Files:**
- Create: `app/static/index.html`, `app/static/app.css`, `app/static/app.js`, `app/static/sw.js`, `app/static/manifest.webmanifest`, `app/static/icon-192.png`, `app/static/icon-512.png`
- Test: `tests/app_screenshots.js` (Node Playwright), output in `docs/evidence/app/` (screenshots only, from sample data)

**Interfaces:**
- Consumes: the Task 3 endpoints and `Authorization: Bearer` header.
- Produces: single-page app with bottom tab bar (Today, Memory, Evidence, Status), PIN screen, pull-to-refresh, "chain verified ✓ / BROKEN ✗" badge, a "last updated" time that shows stale data in amber when offline (service worker caches the last successful `/api/*` GET per tab; PIN token kept in `sessionStorage` only).

Design rules: system font stack (`-apple-system`), 44 px minimum touch targets, `prefers-color-scheme` dark mode, `viewport-fit=cover` plus safe-area insets, no external fonts or scripts (CSP is `'self'`).

- [ ] **Step 1: Write the screenshot script** `tests/app_screenshots.js`: starts the server against a sample DB, logs in, captures the 4 tabs plus the PIN screen at 390×844 (`deviceScaleFactor: 2`) in light and dark, and asserts the document has no horizontal scroll and no console errors.
- [ ] **Step 2: Run** `node tests/app_screenshots.js`. Expected: FAIL (no front end yet).
- [ ] **Step 3: Implement** the static files per the design rules above; render only via `textContent` (never `innerHTML` with API data) so memory text cannot inject markup.
- [ ] **Step 4: Run** the script. Expected: PASS, and read the screenshots to confirm layout.
- [ ] **Step 5: Commit** `feat(app): installable PWA front end` with the screenshots.

### Task 5: Termux run script, docs, evidence

**Files:**
- Create: `app/run-termux.sh`, `app/README.md`
- Modify: `README.md` (one line linking `app/README.md`)
- Test: `tests/test_app_run_script.py`

**Interfaces:**
- Produces: `sh app/run-termux.sh` (sets the PIN interactively on first run via `python3 -m app.set_pin`, then starts the server on the Wi-Fi/Tailscale address from `LEQUTIS_APP_HOST`, default `127.0.0.1`, port 8787, wrapped in `termux-wake-lock` when available). `app/README.md` documents: Termux setup, Tailscale free-tier steps, Add to Home Screen on iOS, PIN reset, and the read-only guarantee.

- [ ] **Step 1: Write failing test** `test_run_script_refuses_without_pin_and_wildcard_host` (runs the script with a missing pin file in non-interactive mode, expects non-zero exit and the message "no PIN set").
- [ ] **Step 2: Run** `python3 -m unittest tests.test_app_run_script -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the script, `python3 -m app.set_pin` (calls `auth.set_pin`), and the README.
- [ ] **Step 4: Run** the full suite: `python3 -m unittest discover -s tests -p "test_app_*.py" -v` and the existing `sh tests/smoke.sh`. Expected: all PASS, existing kernel tests unaffected.
- [ ] **Step 5: Commit** `docs(app): Termux runner and setup guide`.

---

## Self-review

- **Spec coverage:** read-only snapshot (T1), PIN + private bind (T2, T3), four screens + PWA + offline snapshot + dark mode (T4), Termux + Tailscale docs (T5), tests plus screenshot evidence (T1–T5). The spec's "verifier risk" is resolved: chain verification is recomputed from the snapshot in T1, so the kernel verifier never needs write access.
- **Type consistency:** `store.*` signatures and `Auth.login/check` are used identically in T3; token header name is `Authorization: Bearer` in T3 and T4.
- **Proportion:** the plan is about twice the spec's length, mostly interface and test lists; no function bodies.
- **Out of scope, deliberately:** writes from the phone (v2), push notifications, native app.
