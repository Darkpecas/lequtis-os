# Credential locations (pointers only)

Status: pointer note. It contains no secrets, usernames or passwords. Do not add any.

## Rules
- Secret values live only in the owner's password manager, never in this repo, chat, logs or session transcripts.
- Sessions and agents record only the name of the entry and where it lives.
- If a value is needed for a task, ask the owner. Do not guess, search, or reconstruct it.

## Known entries
| Purpose | Where it lives | Notes |
|---|---|---|
| LeQutis backup account | Password manager, entry "LeQutis backup" | Owner's account. Confirm 2FA and recovery codes are stored alongside it. |

## Keys the project needs (not yet set)
| Name | Where it goes | Status |
|---|---|---|
| `LEQUTIS_REVIEWER_API_KEY` | GitHub Actions secret on `Darkpecas/lequtis-os` | Missing. PR #57 `review` check stays blocked until it is added. |

## Update this note when
- a new credential is created,
- a secret is rotated or revoked,
- an entry is renamed or moved.
