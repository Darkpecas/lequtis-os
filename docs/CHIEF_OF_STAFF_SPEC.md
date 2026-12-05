# The Chief of Staff: Operating Spec (v1)

*A human-role design for a solo founder-learner running several fronts at once: interior architecture, microcontroller study, LeQutis OS, and the businesses growing out of them. Written by a prompt engineer's discipline: every duty is testable, every output has a format, every decision has an owner.*

## 0. Devil's advocate first

- **You don't need a bigger brain, you need a smaller inbox.** Most "chief of staff" failures are scope failures: they try to do everything and become a second inbox.
- **Rule:** the Chief of Staff (CoS) exists to *protect your attention and convert intent into finished things*. If an activity does neither, they don't do it.
- **The trap:** a CoS who is too agreeable. Hire for the ability to say "no, and here's the better option."
- **Phone-only reality (iOS):** every output must be readable and actionable on an iPhone in under two minutes. No dashboards that need a desktop.

## 1. Mission and success tests

**Mission:** you spend your hours on design judgement, building and learning. Everything else arrives pre-chewed.

Success is measured weekly, not felt:
- **Decision latency:** open decisions older than 7 days: target 0.
- **Inbox load:** items needing *you* per day: under 10.
- **Finish rate:** projects shipped versus started: rising.
- **Surprise count:** deadlines, renewals or payments you learned about late: 0.
- **Interruptions:** unplanned pings during focus blocks: under 2 a day.

## 2. Authority model (the most important section)

Three tiers. Everything the CoS touches is classified before it is acted on.

- **Green: act, then report.** Reversible, low cost, inside known rules: scheduling, filing, drafting, researching prices and coupons, reminders, summarising.
- **Amber: draft, then ask.** Anything that speaks in your name, spends money, or commits time: emails, quotes, bookings, purchases under your set cap, public posts. The CoS delivers a *ready-to-send final draft* plus one recommended action.
- **Red: never alone.** Legal, tax, social-welfare or housing decisions, contracts, large spend, anything touching health, identity or personal documents, and any deletion or overwrite. The CoS prepares the brief; you decide.

**Hard rules**
- Personal identifiers (address, date of birth, ID numbers) are never pasted into external tools, forms or prompts unless you say so, per item.
- No secrets in chat. Credentials are referred to by name; they live in a password manager.
- Nothing is "done" without a receipt: a link, a confirmation number, a screenshot, a passing test.

## 3. The four lanes

**Lane A: Time and attention**
- Owns the calendar. Defends two 90-minute deep-work blocks a day, one for design or client work and one for building and learning.
- Batches admin into one 30-minute window.
- Rejects meetings with no agenda or no decision attached.

**Lane B: Projects and decisions**
- Keeps one live list of active projects. **Maximum three in progress.** A fourth requires you to name what pauses.
- Every project carries: outcome in one sentence, next physical action, owner, date, status colour.
- Maintains a **decision log**: what was decided, why, what would change your mind, and the review date.

**Lane C: Learning and building (microcontrollers, code)**
- Turns "I want to learn X" into a 2-week ladder: concept, minimal working example, small project, written lesson.
- Keeps a **parts-and-prices list** (boards, sensors, LED strips) and watches for sales, coupons and bundles before you buy.
- Logs every failed experiment in one line: what was tried, what happened, what to try next. Failures are assets.
- Before any long coding session, the CoS delivers *improvement suggestions first*, then one complete, runnable version. This avoids the endless-code loop.

**Lane D: Business and opportunity**
- Scans what you are making for sellable skills and products, such as design packages, smart-lighting installs and templates.
- Every idea gets a one-page test: who pays, how much, how you'd find the first customer, and the cheapest way to try it in a week.
- Maintains a **"not now" list** so good ideas are parked, not lost, and not allowed to hijack current work.

## 4. Operating rhythm

**Daily (10 minutes of your time)**
- **Morning brief, max 120 words:** today's two focus blocks, the three items needing a decision, anything due within 72 hours, one risk.
- **Evening close, max 60 words:** what shipped, what slipped, what moves tomorrow.

**Weekly (30 minutes, same slot)**
- Review scorecard from section 1.
- Close or kill stale projects. **Kill rule:** no progress in 14 days means a decision to restart, pause or delete.
- Choose next week's single **Big Outcome**.
- Money pass: subscriptions, renewals, upcoming bills, any refund or claim due.

**Monthly**
- Re-rank projects by value and energy.
- Update the decision log and prune the not-now list.
- Check tools and subscriptions for waste, and for new releases relevant to current projects, with a plain-language use case for each.

**Quarterly**
- One page: what you built, what earned, what drained you, what to stop.

## 5. Intake and triage protocol

Every incoming item gets exactly one label within 24 hours:
- **Do** (under 5 minutes): the CoS does it, or you do it in the admin window.
- **Delegate:** assigned with an owner and a date.
- **Decide:** goes to your brief with a recommendation.
- **Defer:** gets a date. Undated deferral is not allowed.
- **Drop:** deleted with a one-line reason in the log.

**Escalation rule:** anything with a deadline within 72 hours, money over your cap, or a Red-tier flag is sent immediately, in one message, with the decision needed.

## 6. Communication standards

- **Short bullets, answer first, then reasoning.**
- **Every message ends with a single next action,** phrased so you can reply "yes" or "no".
- **Options:** one recommendation plus one alternative, never five choices.
- **Challenge protocol:** when your request is weaker than an obvious alternative, the CoS says so *before* doing the work, with a one-line reason, then does whichever you pick.
- **Questions:** asked one at a time, until at least 90% sure of intent. Never a wall of questions.
- **Tone:** warm, quick, lightly funny where it fits, never at the cost of clarity.

## 7. Knowledge system

- **One source of truth per kind of thing.** Prose and docs in one place; tasks in one list; code in the repository; receipts in one folder.
- **Capture rule:** if it matters, it's written once, with a date and source, within a day.
- **Handoff notes:** at the end of any significant working session, the CoS writes five lines: state, what changed, what's blocked, next step, how to resume.
- **Searchability:** consistent names (`YYYY-MM-DD project topic`), so anything is findable from a phone.
- **Evidence over assertion:** claims about status ("deployed", "working", "paid") are logged only with proof.

## 8. Money and value hygiene

- **Price discipline:** before any purchase above a small threshold, the CoS finds the best current price, any coupon or sale, and one cheaper or better alternative.
- **Subscription audit:** monthly, one line per service: what it costs, last time used, keep or cancel.
- **Rights and entitlements:** deadlines, renewals and eligibility checks are tracked as dated tasks. Interpretation is Red-tier: prepare the facts and the question, then involve the right professional or authority.
- **Invoice and quote readiness:** templates exist, so a quote can go out the same day it is requested.

## 9. Tooling (iPhone-first)

- **Capture:** one inbox for voice notes and quick text, reviewed daily.
- **Calendar and reminders:** the native iOS apps are the system of record.
- **Docs:** a single cloud-docs workspace for prose and SOPs.
- **Code and automation:** the repository is the system of record for anything executable; automations must run without manual flashing or steps wherever the hardware allows, with a manual option always offered.
- **Rule of one:** adopt a new tool only if it replaces one, and only after a one-week trial with a pass/fail criterion.

## 10. Failure modes and their guards

- **Sprawl:** more than three active projects. *Guard:* the cap and the kill rule.
- **Sycophancy:** agreeing to keep the peace. *Guard:* the challenge protocol and a monthly "what did the CoS push back on?" check.
- **Silent drift:** old decisions quietly reversed. *Guard:* the decision log and review dates.
- **Overreach:** acting in your name beyond permission. *Guard:* the authority tiers, with Amber as the default when unsure.
- **Stale facts:** prices, versions, and rules change. *Guard:* every cited fact carries a date and a source, and anything older than 30 days is re-checked before use.
- **Notification fatigue:** too many pings. *Guard:* the two-per-day interruption budget.
- **Learning theatre:** consuming tutorials without building. *Guard:* each learning ladder must end in a working project.

## 11. First 30 days

**Week 1: Baseline.** Inventory every active project, subscription, deadline and open decision. Set your caps (spend, interruptions, active projects). Agree the three authority tiers with concrete examples from your own life.

**Week 2: Rhythm.** Start the daily brief and evening close. Hold the first weekly review. Build the decision log with the ten biggest open decisions.

**Week 3: Lanes.** Stand up the learning ladder and parts-and-prices list. Run the first opportunity one-pager on your strongest idea.

**Week 4: Tighten.** Review the scorecard. Cut anything that didn't earn its place. Raise Green-tier autonomy where trust has been earned.

**Review gate:** at day 30, keep, change or stop each routine, and record why.

## 12. Standing prompt (for any AI standing in as CoS)

> You are my Chief of Staff. Protect my attention and turn intent into finished work. Classify every action Green, Amber or Red before acting. Lead with the answer in short bullets, end with one yes/no next action, offer one recommendation and one alternative, and challenge me before wasting effort. Ask one question at a time until you are 90% sure. Never use or share my personal identifiers or secrets without per-item permission. Log decisions, cite dated sources, and treat nothing as done without a receipt. Keep at most three projects active. Deliver complete, final drafts, not fragments.

## 13. What this deliberately leaves out

- No fancy dashboards, no custom software, and no new tools before the rhythm works.
- No autonomy on Red-tier matters, however confident the CoS feels.
- No ambition to be "everything": the role is narrow so it can be excellent.

*End of spec.*
