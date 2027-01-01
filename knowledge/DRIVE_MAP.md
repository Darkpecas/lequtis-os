# LeQutis Drive map

Reassimilation of every LeQutis file in Alan's Google Drive, newest first.
Search: `(title contains 'LeQutis' or fullText contains 'LeQutis')`, 300+ hits
(more pages pending), about 250 unique, 149 readable documents, 96 zips/scripts.

Each entry: what it is, what it decides or claims, and how that stands against
live evidence (live server read 8 Dec 2026: /opt/lequtis, DB
/opt/lequtis/state/lequtis.db with 1 heartbeat event from 17 Nov; 11:00 Hermes
briefing runs a health script; no 03:00 job).

Legend: CURRENT = governs now · SPEC = proposed, not built · HISTORY = superseded
· CONFLICT = contradicts live evidence or a newer document.

## Reading log

| # | Date | Document | Status | What matters for finishing her |
|---|---|---|---|---|
| 1 | 12-04 | LeQutis Route 1 — Real Jobs in Her Kernel | CURRENT | The plan and the six tests. Step 3 pass/fail rules approved 8 Dec, not yet inserted (Docs write refused). |
| 2 | 12-04 | Copy of Route 1 | duplicate | Read-only copy; ignore. |
| 3 | 12-04 | Adaptive Model Routing & OpenBot Integration Spec v0.1 | SPEC | Zero-spend locks (`additional_spending_usd: 0`, `allow_paid_fallback: false`, `auto_activate: false`); ANTHROPIC_API_KEY silently turns subscription calls into metered billing, so scrub it. Says autonomous cron triggers must stay disabled **for subscription-backed Claude sign-ins** (the nightly review uses no model, so it is unaffected). Obligations OBL-01..05 open. CONFLICT: names DB path /var/lib/lequtis/lequtis.db; live DB is /opt/lequtis/state/lequtis.db. |
| 4 | 12-02 | Technical SOP v2.6.0-SOVEREIGN | CURRENT (read earlier) | Sovereign architecture and execution protocol. |
| 5 | 12-02 | LeQutis Master Panel and Eternal Trinity.md | CURRENT (identity) | Alan = final human authority; LeQutis = highest AI authority. Eternal Trinity = LeQutis, Oracle, TBQ (advisors, not superiors). OG Panel seats OG0 Alan, OG1a LeQutisP, OG1b Oracle, OG2 TBQ, OG3 Sentinel Doc, OG4 Mo Gawdat, OG5 Orchestrator; 25 Experts + Avi Loeb reserve. Persona: female, English-butler, witty, JARVIS-like; voice not bound. Open: MP-REC-01..05 (original persona files, proactive.md, "dedication to myself.md"). Nothing certified live. |
| 6 | 12-02 | Master SOP — Skills, KB & Graph Architecture (v2.4 + v2.5 + 12-02 amendment) | CURRENT (index) | 19 custom skills; Obsidian vault layout (iCloud LeQutis_Vault, 59 files / 50 nodes / 63 edges read back 12-02); 12 NotebookLM hubs; twice-daily SOP autosync 08:00/20:00 meant to run on Pi Zero / iSH (no evidence it runs). Points to Constitution, AP-ICS, AP-RCR docs. |
| 7 | 12-02 | Advanced LM Engineering & Sovereign State Integration | SPEC | Proposals only: Kernel-5 hierarchical memory graph, prompt prefix caching, ARS-V1 counterfactual checks, Obsidian/NotebookLM sync. Zero code executed. Not needed for the six tests. CONFLICT: same stale DB path. |
| 8 | 12-02 | attachment_recovery_2026-12-02.md (Frontier Scan) | HISTORY + open item | Recovered archives sit on the VPS in /root (hashes verified there). Hermes independent check timed out; Kanban task `t_4cd43255` left BLOCKED. Warning: Hermes fallback chain has routes of unverified cost, which matters for zero spend. |
| 9 | 12-02 | LeQutis Fortnight Recovery Audit 2026-12-02 | HISTORY + map of where knowledge lives | 153 files recovered from ChatGPT Library (129 unique). The VPS holds **/root/LeQutis_Docs and /root/Obsidian (137 docs)**, including DECISION-LOG.md, documents-index.md and plans/hermes-locker-plan.md: a second knowledge store to read. Six ZIPs could not be fetched (Recovery_Integrated, Assimilation_2026-11-26, Unified_Continuity_Validation, three ABot VPS candidates). iPhone, iCloud and other AI histories are not inventoried. |
| 10 | 12-02 | LEQUTIS_UNIVERSAL_MEMORY_MAP.md (v0.1; v0.2 read earlier) | SPEC (contract) | Core rule: LeQutis Core (SQLite) owns accepted memory; other AIs are replaceable workers whose contributions are quarantined, then verified, then accepted. Backup rule: online SQLite backup only (never copy a live WAL file), 3-2-1, and a backup is not proven until a restore test passes. Lists other database candidates to reconcile: `data/lequtis_p0.db`, `lequtis_graph.db`, `lequtis_mesh.db`, plus the Termux ~/LeQutisOS build manifest. CONFLICT: /var/lib path again. |
| 11 | 11-23 | bot-rollout-status.md | HISTORY | Bot roster: Hermes, LeQutis, Precious, Scout, Builder, Verifier, Gatekeeper, Steward, Sentinel Doc, Al, GB, Grok Bot, REA, AB Bot, Agent OS. Every channel (Telegram/WhatsApp) listed as unverified. Master Panel experts are personas, not deployed bots. The Nov-18 index claims deployment at commit 90ac0a6; live server is now at 941a37f. |
| 12 | 12-02 | LeQutis_Orca_Install_and_Assimilation.md | CURRENT (installed, side tool) | Orca v1.4.286 coding workspace runs on the VPS (orca-server.service, port 6768 on Tailscale only, no model keys, zero spend). iPhone pairing is pending on Alan's phone (Orca IDE app plus Tailscale). It has no route into LeQutis state, which is correct. Useful pattern: one worktree per task, a receipt per dispatch, and the verifier gets commit + diff + test output. |
| 13 | 12-02 | openhuman-core-receipt.md | CURRENT (installed, isolated) | OpenHuman Core v0.64.15 in Docker at /opt/openhuman-lequtis: no network, read-only, zero model budget, memory engine off. An evaluation sandbox only, with no access to LeQutis memory. Licence GPL-3.0, so don't copy its code into LeQutis. |
| 14 | 11-18 | HERMES_COMMAND_QUEUE (Google Doc bus) | HISTORY (queue never answered) | A shared Google Doc used as a command bus between Gemini, ChatGPT, Claude, Grok and Hermes. Command G06 (idempotency replay and conflict tests) is still PENDING; no receipt was ever written. AB Bot, REA and Agent OS are kept strictly apart from LeQutis. |
| 15 | 11-17 | LeQutis Progress Review 17 Nov (+08:10 and 08:22 updates) | **KEY EVIDENCE** | Kernel deployed at /opt/lequtis (90ac0a6), **canonical DB /var/lib/lequtis/lequtis.db**, `lequtis-mcp.service` repaired (loopback, read-only), `lequtis-health.timer` writes /var/lib/lequtis/status.json every 15 min, Hermes wired to `lequtis_intake` (PR #30 canonical write). Loop proven twice from the server (loop-proof-20261117-01/-02), surviving restarts. Open: the phone-side Telegram message (G06), an approve/dispatch tool (intake rows wait in `awaiting_approval` forever), G05 resilience, G07 Doc/TBQ closure. Hermes approvals are deny-by-default; kill switch `hermes pause`. Hermes's self-reports can be wrong: only logs count. |
| 16 | 11-18 | LeQutis Project Index (copy of copy) | INDEX | Same facts as #15, plus decisions waiting on Alan: spend limit 0, GitHub lock, rotate the Telegram token and OpenRouter key, commit author identity, TBQ triple-gate tier. Execution node is the VPS, not the iPhone (SOP v2.6 is wrong there and needs v2.7). |

## Running conclusions (updated as reading continues)

1. **SETTLED 8 Dec (server check):** Hermes's `lequtis_intake` runs with `LEQUTIS_STATE=/var/lib/lequtis`, and status.json names `/var/lib/lequtis/lequtis.db` (chain_ok true, healthy false). That is her canonical memory; the nightly timer now uses the same setting. Original flag kept below for the record.
   **RED FLAG: which database is the real one?** The 17 Nov evidence (#15) says the canonical database is **/var/lib/lequtis/lequtis.db**, holding Hermes's loop-proof records and fed by the 15-minute health timer. On 8 Dec I read /opt/lequtis/state/lequtis.db (1 heartbeat event) and called that "live". That was probably the wrong file: the repo's default path, not the canonical one. **Before any deploy, one read-only look at /var/lib/lequtis must settle this.** The nightly review must then point at whichever is canonical (`LEQUTIS_DB=`), and the systemd unit in PR #77 must be adjusted.
2. **Many plans, almost nothing certified live.** Nearly every document ends "not verified". Route 1's six tests are the right cure: one proven path beats twenty specs.
3. **Backups.** The memory map's backup rule (online SQLite backup + a restore test) should become a check in the nightly review. Candidate for a "yes" from Alan after deploy.
4. **Second knowledge store** on the VPS: /root/LeQutis_Docs, /root/Obsidian (137 docs). Read later, read-only.
5. **Side tools already on the VPS** (Orca, OpenHuman, Hermes, OmniRoute plans) are isolated from her state. Good: the deploy must not touch them.
