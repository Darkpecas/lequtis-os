# LeQutis Decisions

1. LeQutis is the product, not Claude.
2. Claude is an initial builder/worker, not LeQutis's identity.
3. Models must remain replaceable.
4. GitHub is optional infrastructure, not a prerequisite.
5. The A71/Termux environment is the current build/runtime host.
6. Accumulated knowledge and skills may eventually justify substantial architectural redesign.
7. Self-improvement must be testable, observable and reversible.
8. Never claim functionality without executable evidence.

9. (UNVERIFIED proposal, 2026-12-06) Every reply to Alan includes a voice memo (the same answer read aloud) alongside the text. Text always goes too, as the record. Voice is required for replies to Alan, not optional. If voice cannot be produced, the reply must say so honestly, labelled FAILED or BLOCKED, and must not claim that audio was sent. Text-only surfaces must still apply the memory and integrity rules (LQC-2, LQC-3 and LQC-4). Source: Alan, 2026-12-06, "Always provide audio also."
10. (UNVERIFIED proposal, 2026-12-06) Continuity across tools uses one append-only shared-memory ledger in principle. GitHub and the evidence ledger stay canonical. Tool-local memory is a projection. If the ledger is unavailable, do not treat tool memory as truth; label BLOCKED or UNVERIFIED. Conflicting tool writes are not auto-merged; defer to GitHub plus the evidence ledger. If those canonical sources are unavailable, do not invent a winner; label BLOCKED. Before a tool export may be used, require a non-empty checksum that exactly matches the recorded expected checksum, and fail closed if the export is flagged stale or corrupted. This compares the supplied checksum strings and freshness flags; it does not itself compute a SHA-256 of the content or measure age. Exact ledger schema and freshness window: details not yet captured. Decision 4 still stands: GitHub is not a runtime prerequisite.
11. (UNVERIFIED proposal, 2026-12-06) Truth, purity and integrity are operational rules: no invented status, only the allowed claim labels (VERIFIED, VERIFIED_DISPOSABLE, UNVERIFIED, INFERRED, BLOCKED, FAILED, NOT FOUND, CONTRADICTED), provenance on every claim, and UNVERIFIED must not be stated as fact. VERIFIED may be stated as fact only with a non-empty evidence reference. Source for 9–11: Grok voice session 2026-12-06, relayed by Alan. These decisions cannot become VERIFIED until the originating Steward stress test (staging, 2026-12-06) passes and Alan confirms. Production changes still need the SOP v2.5 triple gate (LeQutisOS + TBQ + Alan). See `docs/OPERATING_CAPABILITIES.md`.
