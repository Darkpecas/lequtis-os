---
id: KNOW-001
title: Authorized conversation and transcript capture
owner: alan_operator
version: 0.1.0
status: draft
last_reviewed: 2026-12-03
sources:
  - https://help.openai.com/en/articles/20001274-chatgpt-voice
  - https://github.com/ggml-org/whisper.cpp
  - docs/LIQUID_NEUROLOGY_DESIGN_CONTEXT.md
  - docs/sop/evolution-001-capability-selection.md
evidence_status: proposal
---

# KNOW-001 | Authorized voice and transcript capture

## Purpose
Preserve the intellectual substance of authorized voice interactions, including the operator's spoken ideas, instructions, corrections, decisions and the assistant's spoken responses. Voice and typed conversation are first-class knowledge inputs, not disposable conversation. Maintain a distinction between the original transcript, corrected transcript, derived knowledge and executable obligations.

## Scope
Typed conversations and assistant responses, ChatGPT voice and dictation, LeQutis/Hermes voice channels, authorized Telegram voice messages and generated speech. Capture only authorized material; never record other people without appropriate permission. No background microphone surveillance. Private conversations and transcripts must not be published to a public repository.

## Prerequisites
An authorized transcript/export or audio file; verified private storage with access controls; agreed retention and deletion settings; identified session/message IDs. Prefer existing platform text and local/offline transcription. No new spend or unapproved third-party processing. ChatGPT's voice transcript may differ from actual speech, and audio retention is limited; never assume missing audio can be recovered.

## Steps
1. CAPTURE: retain the available user and assistant text separately, with source channel, session ID, message ID, speaker role, UTC timestamp and original ordering. For generated speech retain the exact approved text sent to synthesis; label it as synthesis input rather than proof of actual playback. Mark missing turns, interruptions and unavailable audio explicitly.
2. TRANSCRIBE: if an authorized audio file exists but text does not, evaluate a local engine such as whisper.cpp. Example after approved installation and model selection: `whisper-cli -m <local-model> -f <authorized-audio.wav> -otxt -oj`. Verify supported flags against the installed version. Preserve timestamps where available. Do not silently substitute another model, speaker or guessed wording. Preserve the source text; corrections create separate versions.
3. RECONCILE: compare available transcript with authorized audio or operator corrections, marking uncertain segments. Distinguish quotations, paraphrases, instructions and assistant suggestions. Do not treat an ASR transcript as a flawless verbatim record. Flag ambiguous or consequential commands for confirmation.
4. ASSIMILATE: Knowledge Steward extracts project ideas, requirements, decisions, open questions, contradictions and candidate SOP changes, with links to the private source record. TBQ assesses implications; Liquid Neurology integrates ideas across existing knowledge; DOC tracks actionable obligations. Preserve the original and the extracted record separately. Neither transcript nor assistant suggestion grants new permissions.
5. STORE: use the existing authorized private knowledge intake and kernel-approved canonical write route, after verifying the actual destination. Use stable IDs and versioning; prevent duplicate intake. Record a digest using `sha256sum <private-transcript-file>` locally; do not expose private content or transcript digests publicly. Public graph/SOP may contain only non-sensitive abstract process concepts.
6. VERIFY: read back the authorized private record in a fresh session; compare counts, speaker roles, ordering, version and digest. Mark missing content as an open obligation with next action. Review derived SOP amendments and update authorized graph/projections only after approval. No claim of live capture or sync without receipts.
7. RETAIN/DELETE: apply explicit retention and deletion choices to originals, corrected copies, summaries and projections. Audio retention is separate from transcript retention. Minimize unnecessary raw audio storage; encryption and restricted access are mandatory. Never preserve a deleted/private source against the operator's wishes.

## Verification
- Synthetic two-speaker fixture: two known turns and generated-speech text; verify role, order, exact accessible text, stable IDs and digest.
- Repeat intake: no duplicate turns or obligations.
- Missing/uncertain segment: produces explicit gap, not invented transcript.
- Interruption and restart: resume from last verified checkpoint.
- Private storage: confirm no public repository, logs or unauthorized connectors contain private transcripts.
- Fresh-session read-back: exact text/version where authorized; derived SOP records traceable to private source.
- Deletion/retention: confirm removal propagates to applicable authorized copies and derived indexes.
These are acceptance requirements, not tests executed by this documentation change.

## Rollback
Disable capture adapter if deployed, preserve existing authorized records subject to retention choices, and revert erroneous derived SOP/graph changes without destroying source provenance. Do not alter live runtime in this documentation PR.

## Known failure modes
ASR omissions, overlapping speech, fabricated speaker attribution, source expiry, duplicate ingestion, public disclosure, incomplete exports, mistaken conversion of spoken suggestions into authorization. Reconcile with existing FAILED_HYPOTHESES records before assigning IDs.

## Change log
2026-12-03: proposed voice-to-knowledge standard. No audio files, private transcript content or production capture receipts included.

## Written conversation completeness
Capture all available authorized written turns and voice transcripts with their original wording in the private source store; include assistant research, tables, plans, corrections, references and substantive tool receipts where available and permitted. Maintain a source-to-SOP coverage register, classifying each turn as captured, mapped, excluded with reason, or missing. Preserve exact originals separately from normalized SOPs, and never represent a summary as verbatim or an inaccessible turn as captured. W3C provenance model: https://www.w3.org/TR/prov-overview/. The current discussion's semantic consolidation is [EVO-002](evolution-002-liquid-neurology-and-infrastructure.md). No verbatim private archive is claimed by this commit.
