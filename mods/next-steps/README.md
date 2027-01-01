# next-steps (Claude Code mod)

A subordinate resource of LeQutis: it never owns data, it only reads state and appends to a ledger.

- **Every reply** ends with three high-impact, goal-oriented "Next steps" (theme, effort, first action, one challenge option).
- **Grounded:** each prompt includes the head of `BUILD_STATE.md`, so suggestions follow the real milestone.
- **Learns:** when you pick, skip or defer suggestions, Claude calls `mcp__next-steps__log`, which appends to `knowledge/NEXT_STEPS_LEDGER.jsonl` (same style as `FAILED_HYPOTHESES.jsonl`; no canonical schema change, no GitHub dependency). A per-theme acted/skipped summary is fed back into the prompt.

## Use
Cloud session: copy or symlink this folder into the session's dev-mods folder and accept "Turn on the mods".
Local: `claude --plugin-dir mods/next-steps`.

## Check
`claude plugin validate mods/next-steps` and `claude plugin test mods/next-steps`
