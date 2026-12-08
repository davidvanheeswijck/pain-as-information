# Intent: act on the external review of 8 December 2026

Author: the programme owner (the request below); the session wrote the rest
Status: accepted 08/12/2026
Area: programme
Source: Claude Code session, 08/12/2026 (also in the owner's decision ledger)

## In the owner's words
> "can you ask agy to review the project and see how it can help or improve the project ?" (08/12/2026)

> "yes go ahaed and you can start on the other improvements" (08/12/2026), in reply to the review's findings and to the offer of a list of papers to read in full.

## Problem
An external, read-only review of the public repository found: details that together help identify the person whose illness motivated the work; stale counts and statements at the front door; a correction that never reached one brief; defects in the citation checker and the privacy check; tests that CI does not run.

## What is done under this intent
| ID | Decision | State |
|---|---|---|
| XR-1 | The list of institution names leaves the public privacy check and moves to a local, untracked file. Case-specific phrases in public text are generalised. | built (PR #33); history and the remaining reference-centre names await the owner |
| XR-2 | Stale counts, indexes and statements are corrected; where a brief is corrected, a dated note is added and the original text stays readable. | built (PR #34) |
| XR-3 | Defects in the citation checker, the privacy check and the verdict helper are fixed; CI runs the verdict tests and a new check of the evidence folder. | built (PR #35), running in CI |
| XR-4 | A person reads the key papers held only as abstracts; the briefs are updated from what is read. No prediction is registered. | list of ten papers handed to the owner 08/12/2026; reading not started |
| XR-5 | A plain-language companion of questions for a treating team, and the evidence first on the dashboard. | companion built (this PR); dashboard in a sibling PR |

## Not decided here (the owner's to decide)
- Whether the git history is rewritten to remove what is corrected under XR-1.
- Whether the owner's name and email stay in `CITATION.cff`.
- The four drafted points of D-004, still pending confirmation.

## Limits
This stays inside D-004: no prediction, no conjecture, no simulation. Nothing here is medical advice.
