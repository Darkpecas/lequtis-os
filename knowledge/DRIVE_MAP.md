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
