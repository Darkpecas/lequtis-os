# Assimilation review: eight "Claude skills" from a video

**Disposition:** `SELECTIVE_HARVEST`: three test rules and one gate idea. Nothing installed.  
**Review date:** 2026-12-27  
**Candidate:** Simon Scrapes, "Every Life-Changing Claude Cheat Code That ACTUALLY Works", <https://youtu.be/eNxW99ua70Y>  
**Baseline:** `Darkpecas/lequtis-os`, main at `776d90e`

## Evidence boundary

- The video was read through its automatic captions, which can misspell names.
- Stars, licences and dates for seven repositories came from the GitHub search API on the review date.
- Read at source: the `SKILL.md` for Darwin and the opening and headings of the one for book-to-skill; README text for Graphify, Archify, Hallmark, codebase-to-course and ScrapeCreators; the OpenShot 4.1 announcement.
- No candidate was installed or run. Bundled scripts were not audited.

## Candidates

| Candidate | Stars | Licence | Decision for LeQutis |
| --- | --- | --- | --- |
| [alchaincyf/darwin-skill](https://github.com/alchaincyf/darwin-skill) | 7,472 | MIT | `HARVEST` the test rules below. Do not install. |
| [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify) | 165,542 | Apache-2.0 | `EVALUATE` the code-only pass. |
| [Nutlope/hallmark](https://github.com/Nutlope/hallmark) | 73,132 | MIT | `HARVEST` the tiered gate idea. Do not install. |
| [virgiliojr94/book-to-skill](https://github.com/virgiliojr94/book-to-skill) | 41,111 | MIT | `WATCH`. Distilled copyrighted books must not enter this public repository. |
| [tt-a1i/archify](https://github.com/tt-a1i/archify) | 114,627 | Apache-2.0 | `IGNORE` for the runtime. |
| [zarazhangrui/codebase-to-course](https://github.com/zarazhangrui/codebase-to-course) | 5,917 | none found | `IGNORE`. With no licence, copy nothing. |
| [ScrapeCreators/social-media-research-skills](https://github.com/ScrapeCreators/social-media-research-skills) | 10,242 | MIT (data API is paid by credits) | `IGNORE`. |
| [OpenShot 4.1 command line](https://www.openshot.org/blog/2026/10/25/openshot-41-direct-text-editing-auto-optimize-command-line-editing/) | 6,989 (`openshot-qt`) | not classified by GitHub | `WATCH`. The command line is marked experimental. |

## Where the video differs from the source

- It says three blind judges. Darwin 3.1.0 sends two judges to compare a new version with the old one.
- It says one change at a time. Darwin 3.1.0 bundles the evidence-backed edits into one package and tests them together.
- It says a skill "only ever" gets better. Darwin defaults to two development and two held-back tests, and its own report template says so few tests show only large differences.
- It presents reading `SKILL.md` as the install check. That misses bundled scripts, hooks, later package downloads and version checks. Darwin's `SKILL.md` is written in Chinese and runs a `git ls-remote` version check.
- Graphify parses code locally with no model. Documents, PDFs, images and video (the transcript use shown in the video) go through a model.

## Harvest

### Skill admission test rules (from Darwin)

1. **No-skill control.** Run every test with and without the candidate. No measurable difference means narrow it, shorten it or reject it.
2. **Blind judging.** The judge is not told which output used the candidate.
3. **Tie rule.** Keep an edit on a tie only if it passes more checks, or passes the same checks with shorter text.

**Gap this fills.** `core/skills.py` moves a skill to `SANDBOXED` on a `PASS` receipt that is isolated and bound to an artifact hash. It requires no control result and no held-back result. `eval/swarm/` already uses a single-worker arm and code-level held-back answer keys, but it tests swarm arrangements, not skills.

**Proposed next step (not implemented).** Add `control_result` and `holdout_result` to the test receipt and reject admission without them, with tests for both refusals.

### Tiered gates (from Hallmark)

Hallmark splits checks into a floor that never ships when failed, default habits that may be overruled with a recorded reason, and finish checks that never block. Worth considering for verification gates. Not implemented.

## Proposed test for Graphify

On a disposable checkout, install the official `graphifyy` package at a pinned version (other `graphify*` packages are not affiliated), run the code-only pass with no API key, and ask three dependency questions with known answers. Adopt nothing unless all three are right and nothing leaves the host.
