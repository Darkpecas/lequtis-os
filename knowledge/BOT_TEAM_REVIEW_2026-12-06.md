# Bot Team Review and Improvement Plan (6 Dec 2026 snapshot)

Written by Gemini from Alan's bot profiles, 2 Dec exports and recent
transcripts. Gemini could not save it to Google Drive (storage full), so Alan
asked for it to live here instead (9 Dec 2026).

This is advice, not a decision. Nothing here retires, merges or schedules a bot
until Alan says yes.

## Where it stands now (9 Dec 2026)

| Gemini's action | Status on 9 Dec |
|---|---|
| 1. One daily brief with one decision | Half-built. LeQutis now runs a nightly self-care review at 03:00 and asks Alan one question (night 1: 9 Dec, 7/8 checks). Missing: the question does not reach Alan's phone yet (Telegram yes/no/later into `lequtis.py answer`). |
| 3. Protect `main` | Done. Merges need the `verify` check and an independent reviewer pass on the same head. |
| 4. Fix server access once | Done. Server work goes through a direct connection; the phone reaches server apps over Tailscale (Apps page on port 10443). |
| Credit squeeze | Covered by the zero-spend rule: free models only. |

Where we disagree with the plan (open for Alan's decision):

- **One front door.** The plan names Precious as the front door. LeQutis is
  meant to be Alan's partner, so two front doors would compete. Suggestion:
  LeQutis is the front door; Precious becomes her voice (Eve).
- **No second morning brief.** Steward's brief would duplicate LeQutis's
  nightly review. Feed Oracle, Verifier and Grok Bot signals into her review
  instead of building another one.

Next real gaps, in order:

1. Her nightly question reaches Alan's phone, and he answers yes, no or later.
2. Decide the front door; other bots feed into it.
3. Alan retires the low-value bots himself (they live in apps outside this
   repo).

---

## Refined plan (Claude, 9 Dec 2026)

**One rule:** one front door (LeQutis), one question a day, one place for
knowledge (her memory). The other bots are specialists that feed her; they
do not each talk to Alan.

**Health rule:** quiet hours from 23:00 to 07:00 Dublin time. She holds her
question until morning, and no bot pings Alan at night.

**Money rule:** zero spend. Any bot that needs paid credits to be useful is
parked, not topped up.

### The team after the refit (16 bots down to 11)

| Group | Bots | How they work |
|---|---|---|
| Front door | **LeQutis** (with **Precious** as her voice, Eve) | Alan talks to her. She asks the one daily question. |
| Feeds her daily | **Grok Bot** (life admin), **Verifier** (checks claims) | Each writes one short line into her intake; she decides what reaches Alan. |
| Independent guard | **Gatekeeper** | Stays separate from building and merging (Alan's 6 Dec rule). Read-only. |
| Feeds her weekly | **Agent of Knowledge** (absorbs Curator and YT'r), **Sentenal Doc** | One weekly note each, into her intake. |
| On demand only (no routines) | **The Oracle**, **Scout**, **Builder**, **dr eggbot** | Used when Alan or LeQutis asks. |
| Parked until 9 Jan | **X Growth Bot** | Keep or retire on 9 Jan, based on whether it saved time. |
| Retired | **Curator, Al, GB, YT'r**; **Steward** merges into LeQutis (her agenda is the task register) | Export first, then archive, not delete, so nothing is lost. |

### Steps, in order (each needs Alan's yes)

| # | Step | Who | Effort |
|---|---|---|---|
| 1 | Her nightly question reaches Alan's phone on Telegram; he taps yes, no or later. Run it for one week before steps 3 to 6 | Claude | One PR |
| 2 | Switch off GB's 09:00 PR watch; confirm Precious's 15-minute watch is off | Alan | 5 minutes |
| 3 | Export, then archive Curator, Al, GB, YT'r | Alan | 15 minutes |
| 4 | Grok Bot writes its life-admin flags into her intake, so the morning question can include one money or security flag | Claude, then Alan tests | One PR |
| 5 | Quiet hours in her code: questions after 23:00 wait until 07:00 | Claude | Small PR |
| 6 | 9 Jan review: one number per bot, "minutes saved this month". Zero means archive | Alan and LeQutis | 15 minutes |

### Devil's advocate (Hermes, 9 Dec 07:15) and what changed

Hermes attacked both plans. Its points, and our answer:

- **Merging Gatekeeper into Verifier breaks Alan's 6 Dec rule** that the guard
  stays independent of building and merging. *Accepted:* Gatekeeper stays
  separate (11 bots, not 10).
- **Build the pipe to the phone first, run it a week, then change anything
  else.** *Accepted:* step 1 now has a one-week trial before steps 3 to 6.
- **A spoken morning memo becomes a chore.** *Agreed:* no voice memo; one
  tap-to-answer question.
- **"LeQutis is unhealthy, so she should not be the front door."** *Checked,
  not true today:* `status.json` reads healthy, and the 9 Dec alarm test ran
  three pretend nights at 8/8 checks with no repeated question. The point
  stands as a rule: she only takes the front door while she stays healthy.
- **No budget shown for new routines.** *Covered:* zero spend; nothing new is
  scheduled except her own free nightly review.

---

## Gemini's plan (as received)

**North star:** AI is a tool for a better life. A bot earns its place only if
it gives back time, focus or health, helps Alan learn, or moves LeQutis
forward. With credits at about $2.45, the audit found 3 Good, 8 Needs Work and
5 Retire or Merge across 16 bots. It also highlighted the missing daily
morning brief that turns everything into one decision a day.

### Every bot at a glance

| Bot | Current job | Value to Alan's life |
|---|---|---|
| Precious | Coordinator: relays messages, writes Hermes briefs, Eve voice | High (front door) |
| Grok Bot | Life admin: card failures, breach alerts, refunds, VPS, OpenMausBot export | High (money, accounts, security) |
| Steward | Task and receipt register, knowledge-base sync, daily brief | High potential if the daily brief is wired |
| Verifier | Independent checker and red-teamer for claims and PRs | High (keeps LeQutis honest) |
| Agent of Knowledge | Learns from what Alan watches, reads and says; links it; feeds Alan and LeQutis | High (learning, if ingest delivers) |
| Scout | Finds and files primary-source evidence; keeps persona dossiers current | Medium (learning) |
| The Oracle | Predicts the next three highest-impact steps | High if feeding the daily brief |
| Sentenal Doc | Dropped-work tracker across sources | Medium |
| Builder | Turns one approved task into one reviewed PR | Medium (LeQutis progress) |
| Gatekeeper | Read-only guard for G01 to G12 gates and merge policy | Low right now |
| Curator | YouTube history review | None now |
| Al | All-round LeQutis assistant (2 Dec export) | Low |
| GB | LeQutis build assistant (2 Dec export) | Low |
| X Growth Bot | Drafts X posts, replies and clips for approval | Unclear |
| YT'r | Undefined | None yet |
| dr eggbot | Designs new bots | Indirect |

### Overlaps and merges

- **Knowledge:** Agent of Knowledge owns ingestion and linking (YouTube first,
  then LLM chats). Doc is scoped to dropped work; the Hermes /root brief feeds
  Agent of Knowledge. Steward writes the brief. Retire Curator.
- **Generic helpers:** Keep Grok Bot as life admin; retire Al and GB.
- **Truth and gates:** Fold Gatekeeper into Verifier for one PASS/FAIL voice.
  Keep The Oracle advisory and on demand.
- **Relays:** Route through Precious rather than through GB or Steward.
- **Research:** Deep research stays in Scout's lane, not Verifier's.
- **Video:** YouTube learning under Agent of Knowledge; clips under X Growth
  Bot if it stays. Retire Curator and YT'r.

### Routines (from 2 Dec exports and transcripts)

- Precious: Hermes, WhatsApp and Telegram watch every 15 minutes (keep off to
  save credits).
- GB: LeQutis PR watch daily at 09:00 (flagged for deletion).
- Sentenal Doc: weekly dropped-work sweep, Mondays 08:00 (resume after the VPS
  fix).
- Agent of Knowledge: weekly connections, Sundays 09:00 (start after first
  ingest).
- Grok Bot: inactivity check-in (ran 5 Dec 10:10; keep).
- Black Builder: Google AI Pro check (ran 27 Nov).
- dr eggbot: friction and routine health checks (weekdays and Mondays).
- Unscheduled: Steward's daily brief was not active. Al, Verifier, Scout,
  Steward, Builder, Gatekeeper, Curator and X Growth Bot had no routines in
  their exports.

### Friction themes

- **Credit squeeze:** stop/pause commands (16 to 18 Nov) and repeated balance
  warnings (2 to 6 Dec).
- **VPS access drops:** Doc access issues (2 to 4 Dec, retries 6 Dec), Precious
  losing its SSH address after a box refresh (6 Dec), Agent of Knowledge SSH
  failure (6 Dec), Gatekeeper Hostinger timeout (12 Nov).
- **Shifting handoff targets:** AB Bot (18 Nov), Hermes (2 Dec), OpenMausBot
  exports (2 Dec), with older handoff instructions still appearing.
- **Unowned knowledge:** no single knowledge manager, leading to
  voice-transcription guesswork.
- **Short or rapid messages:** cut-off prompts and quick corrections cause
  re-asks or abrupt stops.
- **Persona churn:** several rewrites of The Oracle on 6 Dec.
- **Late-night sessions:** activity between 23:49 and 05:54 Dublin time (4 to
  6 Dec), cutting into sleep and health.
- **Duplicate replies:** near-duplicate reports add reading load and cost.

### Top 10 actions (ranked by real-life payoff)

1. Morning voice brief from Steward: Oracle's top step, Verifier's status and
   Grok Bot's life-admin flags in one spoken memo with one decision.
2. Precious as the single front door, so Alan stops relaying messages by hand.
3. Branch protection on `main`.
4. Fix VPS access once and document it (one repeatable path, or route VPS work
   through Hermes).
5. Grok Bot dedicated to life admin: money, accounts, security, mail, refunds,
   check-ins.
6. Retire Curator, Al, GB and YT'r.
7. Settle knowledge ownership: Agent of Knowledge ingests and links, Doc tracks
   dropped work, Steward writes the brief.
8. One gate voice: merge Gatekeeper into Verifier; Oracle on demand.
9. Routine hygiene: delete GB's PR watch, keep Precious's 15-minute watch off,
   start Agent of Knowledge's weekly report after first ingest, resume Doc's
   sweep after the VPS fix.
10. Decide X Growth Bot (weekly draft batch or retire) and scope the 14
    continuity skills to Steward and Doc only.

### Audit scope and caveats

- All 16 profiles were read. Al, GB, Precious and YT'r had empty profile
  descriptions; 2 Dec exports filled in where present.
- Transcript reads were capped at about the newest 30 to 60 messages per bot,
  plus targeted searches.
- Live routine listings were not available; health checks were applied by
  hand. Whether the OpenMausBot move went ahead after 2 Dec was not visible.
