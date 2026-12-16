# LeQutis Phone App — Design (v1, read-only)

Status: **draft for approval**. Nothing is built until this is approved.

## Intent and why
Alan wants a free, Apple-standard-feeling app on his iPhone to see what
LeQutis is doing: agenda, memory, evidence and status. Today LeQutis is a
Python CLI kernel with no screens. He is iPhone-only for now (no iPad, no
Mac), so the app must need no Mac, no App Store and no paid service.

## Goals
- Read-only view of kernel state from an iPhone, installable on the Home
  Screen (PWA).
- Free to run and host; no build tooling that needs a Mac.
- Apple-standard look: clean, dark mode, large touch targets.
- Private by default: personal data never leaves Alan's own devices.

## Non-goals (v1)
- Writing to the kernel (starting goals, editing memory). That is v2.
- Native iOS app, App Store, push notifications.
- Any change to the canonical schema or kernel behaviour.

## Anti-goals
- Publishing memory or evidence anywhere public. The repo is public, so
  GitHub Pages / any repo-hosted copy of live state is ruled out.
- Claiming a screen works without evidence it ran against real data.

## Constraints (from the repo)
- Kernel runs on the A71 in Termux (DECISIONS.md #5); state is gitignored
  SQLite (WAL) under `state/`.
- Decision 7: changes must be testable, observable, reversible.
- Decision 8: no functionality claims without executable evidence.
- Schema tables used: `identity`, `memory`, `agenda`, event/audit tables
  (hash-chained), gate ledger via `core/lequtis.py gates`.

## Approaches considered
1. **Static site on GitHub Pages / Vercel.** Free, but cannot see the
   SQLite state, and publishing it would expose personal data. Rejected.
2. **Server on the A71 serving a PWA to the iPhone (recommended).** Free,
   private, reads state in place. Reached over home Wi-Fi, or Tailscale
   free tier away from home. Cost: A71 must be awake and reachable.
3. **Native SwiftUI app.** Best polish but needs a Mac/Xcode. Ruled out by
   the iPhone-only constraint.

Recommended: **2**. (Alan has not yet picked; approval of this doc is the pick.)

## Design
- `app/server.py`: stdlib-only Python HTTP server, opens SQLite read-only
  (`file:...?mode=ro`), JSON endpoints: `/api/today`, `/api/memory?q=`,
  `/api/evidence`, `/api/status`. Binds to the LAN/Tailscale interface only.
- `app/static/`: plain HTML/CSS/JS, no build step; `manifest.webmanifest`
  and a service worker for Home Screen install and an offline snapshot.
- Screens: **Today** (agenda + open gates, next action first), **Memory**
  (search), **Evidence** (audit trail with "chain verified" badge from the
  existing verifier), **Status** (heartbeat, last loop run).
- Auth: PIN stored hashed in a local file outside the repo; required for
  all `/api/*`.
- Tests: run the server against a throwaway kernel DB with sample data;
  screenshot each screen with Playwright at phone width for evidence.

## Decided by Alan
- Free, iPhone-only, PWA, Apple-standard UI, read-only first.

## My calls (veto any)
- Stdlib Python + vanilla JS (no frameworks) so it runs in Termux.
- PIN auth, private-network binding only.
- Tailscale free tier for away-from-home access.
- Code lives in `app/` in this repo; state never committed.

## Left to the builder
- Exact visual styling, empty/error states, polling interval, how the
  verifier's chain check is invoked read-only.

## Open risks
- A71 sleep/battery management in Termux may drop the server.
- Verifier may need write access (lock files); if so, wrap it or show last
  stored result instead of re-running.
