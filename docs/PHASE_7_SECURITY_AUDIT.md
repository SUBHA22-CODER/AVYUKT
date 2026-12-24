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

## 4. What became of the suspicions

| No. | Result |
|---|---|
| S1 | **Real.** A 200 KB chunked body was accepted. Fixed (F1) |
| S2 | **Real.** Fixed (F4) |
| S3 | **Partly real.** Strange lengths are refused properly. A NUL character in an address gave a false "database unavailable" on PostgreSQL. Fixed (F5) |
| S4 | Real but small. Accepted (O6) |
| S5 | **Real.** The operator can now choose (F8); the default is unchanged (O3) |
| S6 | **Real.** Fixed (F2) |
| S7 | **Real.** Fixed (F3) |
| S8 | **Real.** Fixed (F6) |
| S9 | **Real.** Fixed (F7) |
| S10 | **Not real.** Extreme values are refused or stored without harm |

## 5. Findings that were fixed

Severity says what could happen if the server were public. Today it is reachable from this computer only.

| No. | Severity | Finding | Fix | Evidence |
|---|---|---|---|---|
| F1 | High | Anyone, without a key, could avoid the 16 KB limit with a chunked body and fill the server's memory | Chunked bodies are refused (`411`) | `test_size_limit_cannot_be_avoided_with_a_chunked_body`, on a real server |
| F2 | Medium | 1,200 hazards in one place, which one faulty or stolen node can make in ten minutes, cost 0.8 s of processor time for every open rider search | Only neighbouring reports are compared. Same results, 0.85 s down to 0.02 s for this step | `test_grouping.py`, including 30 random comparisons with the old way |
| F3 | Medium | One damaged row in a node's queue stopped all later warnings from that node for ever | The row is removed, logged and reported as a queue fault | `test_one_unreadable_event_does_not_block_the_others` |
| F4 | Low | Refusals (411, 413) and internal faults lacked the security headers. The log of an internal fault held its full text, which may contain a position | Headers on every answer; only type and place are logged | `test_every_answer_has_the_security_headers`, `test_an_internal_fault_reveals_nothing` |
| F5 | Low | Odd names in an address reached the database | Refused by format (`422`) | `test_odd_names_in_an_address_are_not_a_database_fault` |
| F6 | Low | A node name used twice in the settings silently replaced the first key | The server refuses to start, without repeating the keys | `test_doubtful_node_keys_stop_the_start` |
| F7 | Low | Text logs, meant for a terminal, did not hide known secrets | Hidden in both styles | `test_known_secrets_are_hidden_in_every_log_style` |
| F8 | Medium | After revoking a stolen or faulty node's key, its false hazards went on warning riders for up to ten minutes, and the operator was not told | The answer now gives the number still live. `?hazards=retract` withdraws them together with the key, in one step | `test_operator_can_withdraw_…`, `test_a_hazard_that_another_node_also_reports_stays`, and two more, on both databases |

**Why F8 is not automatic.** Both choices can do harm. Leaving false hazards tires riders and costs trust. Withdrawing true ones takes a warning away from someone about to need it, for example when a key is only being replaced. The server cannot know which case it is, so the old behaviour stays the default and the operator decides. Independent reports by other nodes are never withdrawn, and neither are the node's fault reports.

No critical finding, and no way around a login, was found.

## 6. Open findings

| No. | Severity | Finding | Needed |
|---|---|---|---|
| O1 | High before any use outside this laptop | Plain HTTP: keys, the operator token and rider positions could be read on the way | HTTPS |
| O2 | Medium | One operator token for everyone. Tokens and node keys never expire, and the log does not say which person acted | Separate operator accounts |
| O3 | Low | Withdrawing is a request to the server only; the dashboard has no button. Keys written in `AVYUKT_NODE_KEYS` can only be removed by a restart, and their hazards closed one by one. A report already being stored at the moment of revoking can still slip in; it expires within ten minutes | Owner: is keeping them the right default? |
| O4 | Medium | A node with a valid key can report a hazard anywhere. Nothing checks whether the place is plausible | Rules for each node, or confirmation by a second one |
| O5 | Low | Checked on 2026-12-24 with `scripts/check_dependencies.py`: none of the packages AVYUKT uses has a known fault. `pip` 24.0 and `setuptools` 65.5.0, which only install packages, have some. Versions are ranges, not fixed | Update both installers after approval; repeat the check before a release |
| O6 | Low | A wrong node key costs one small database search, even over the limit. Refusing earlier could lock out good nodes at the same address | Accepted |
| O7 | Low | The backend uses the database owner's account. There are no backups | Before real use |
| O8 | Low | Behind Docker or a proxy, all riders can share one request limit | With the HTTPS arrangement |
| O9 | Low | Very slow connections are not cut off, and answers name the web server program | With the HTTPS arrangement |
| O10 | Low | A stolen node holds unsent hazard positions, and its key, as readable files | Phase 8 |
| O11 | Note | Commit author details are part of the git history and become public with a push | Decide before pushing |
| O12 | Medium | The phone's video and positions cross the hotspot unencrypted (`receive_location.py`, added 2026-12-24). It needs a token of at least 16 characters, limits sizes, logs no position and keeps only the newest one | Private hotspot only; HTTPS before any other use |

## 7. What was tried

| Area | Result |
|---|---|
| Login and roles | 6 operator and 2 node addresses, each with 9 kinds of wrong credentials, on both databases: always `401`. Another node's key: `403`. Revoked and replaced keys: `401`. **Expired keys could not be tested, because keys do not expire** (O2) |
| Replay | A copied request with a revoked key fails; a copied event is stored once; a hazard closed by an operator stays closed |
| Input | 10 malformed bodies at 3 addresses, 6 hostile texts in every text field, 12 extreme values: refused, or stored as plain text |
| SQL | All values are parameters. The fixed parts of the statements contain no outside text (read by hand) |
| Pages | HTML and script text from nodes and server is shown as text. A script forced into the page is blocked, and so are requests to other servers |
| Other websites | No permission to read answers is ever given; no cookies are used |
| Secrets | None in pages or logs. 256 versions of files in the whole git history: only made-up keys in two test files |
| Privacy | Rider positions appear in no address, log or stored table; answers name no node |
| Redirects | The sender does not follow them, so the key stays home (test from Phase 5) |
| Limits | Guessing keys stops at 120 a minute without locking out real users; rider searches at 600 |
