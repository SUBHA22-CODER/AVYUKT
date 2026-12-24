# Phase 7: Security audit

**Scope:** the AVYUKT repository on one laptop, starting from commit `9d6cf1a` (2026-12-24). No hardware, phone, public server or outside system was tested. The audit and the fixes were made by the same author, so an independent review is still needed.

## 1. What was read

| Area | State before Phase 7 |
|---|---|
| Repository | Branch `feature/avyukt-product`, clean, never pushed |
| Programs | FastAPI backend, edge program, two plain web pages, no build step |
| Who may do what | Riders: open, rate limited. Nodes: one key each. Operators: one shared token |
| Storage | SQLite, or PostgreSQL with one migration |
| Tests | 556 Python, 29 JavaScript, 33 browser; CI file exists but has never run on GitHub |

**Already in place and covered by tests:** keys compared in constant time and stored as fingerprints; a node can only write its own events; rider positions are neither stored, logged nor put in addresses; strict input formats; database values always passed as parameters; pages write text, never HTML; content policy limited to this server; no interactive API pages; the sender refuses redirects; containers reachable from this computer only.

## 2. Suspicions to test

Written before any test was run. Section 4 says what became of each.

| No. | Suspicion |
|---|---|
| S1 | A request with both `Content-Length` and chunked encoding may pass the 16 KB limit |
| S2 | Refusals made early (411, 413) and server errors (500) lack the security headers |
| S3 | A strange `Content-Length`, or odd text in an address, may cause a 500 or a false "database unavailable" |
| S4 | A wrong key costs a database search even when the caller is already over the limit |
| S5 | Hazards of a revoked node stay live, and riders keep being warned |
| S6 | Many live hazards in one place may make the open rider search very slow |
| S7 | One unreadable row in the node's queue may block all later events for ever |
| S8 | Node names in `AVYUKT_NODE_KEYS` are not checked; a repeated name silently replaces the first |
| S9 | With text logs, secrets are not hidden |
| S10 | Extreme numbers, dates and text may be accepted and break the dashboard afterwards |

## 3. Test plan

**Security**, on both databases where storage is involved: every protected address without, with a wrong, another node's, a revoked and a swapped key; malformed bodies; SQL and HTML text in every text field, including display in a real browser; cross-site requests and headers; secrets in logs, pages and all of the git history; replay, copies and operator actions; redirects; rate and size limits. S1 is tested against a real server with raw connections.

**Reliability:** the existing suites already cover offline delivery, expiry, GPS loss, clocks and recovery. They are run again, and gaps such as S7 are added.

**Performance**, with fixed limits:

| Limit | Value |
|---|---|
| Requests in one measurement | at most 1,000, by at most 8 callers at once |
| Stored events | at most 20,000, in a temporary database |
| Time | at most 60 s for each measurement |
| Automatic stop | backend above 500 MB, laptop memory above 90 %, or more than 1 % of answers failing |

One longer run (30 minutes at the normal 5 pictures a second) looks for growing memory, as the project plan asks. It runs at normal speed, not as a stress test, and stops itself at the same memory limits.

**Not possible here:** checking installed packages against a list of known faults needs a new tool and outside access. It is listed as open, not as passed.
