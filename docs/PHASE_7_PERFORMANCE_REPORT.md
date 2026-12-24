# Phase 7: Performance report (Laptop)

**These are laptop figures. They say nothing about the speed of the Arduino UNO Q or of a public server.**

## Setup

- Windows 11 laptop, 12 logical processors, 16.9 GB memory, Python 3.11.9, on 2026-12-24, code of this phase.
- PostgreSQL 16 with PostGIS in Docker; SQLite as a file.
- 20,000 made-up events, 2,000 of them live. Test program, backend and database share the laptop, so they slow each other down.
- Three runs on each database, one after another. Median and P95 are the middle one of the three runs; the maximum is the highest of all.
- **Limits:** at most 1,000 requests and 60 s for each measurement, at most 8 callers, automatic stop at 500 MB for the backend, 90 % of the laptop's memory, or 1 % failed answers. No limit was reached in these runs.

```powershell
.venv\Scripts\python scripts/measure_performance.py
.venv\Scripts\python scripts/measure_performance.py --database postgresql://test:test@127.0.0.1:55432/test
```

## Backend, milliseconds

| Measurement | Requests per database | SQLite median / P95 / max | PostgreSQL median / P95 / max |
|---|---|---|---|
| Rider search, nothing near | 1,500 | 3.2 / 4.4 / 24.9 | 19.6 / 29.5 / 61.9 |
| Rider search, 5 hazards | 1,500 | 3.9 / 5.5 / 31.2 | 23.7 / 31.5 / 63.9 |
| Rider search, 5 hazards, 8 at once | 3,000 | 27.2 / 42.1 / 81.7 | 57.1 / 121.9 / 215.1 |
| Rider search, 1,200 hazards in one place | 60 | 136 / 170 / 212 | 198 / 301 / 307 |
| New event | 900 | 12.9 / 17.3 / 62.1 | 31.5 / 42.7 / 133.5 |
| New event, 8 at once | 2,400 | 70.8 / 97.2 / 141.1 | 58.7 / 97.3 / 147.5 |
| Heartbeat | 900 | 5.4 / 9.3 / 36.7 | 9.9 / 16.1 / 54.8 |
| Dashboard: nodes | 600 | 2.6 / 3.5 / 29.7 | 13.5 / 19.9 / 52.9 |
| Dashboard: 100 active events | 300 | 31.8 / 46.1 / 64.3 | 67.2 / 89.3 / 108.8 |
| Dashboard: 100 closed events | 300 | 33.5 / 46.6 / 87.3 | 53.0 / 72.5 / 92.7 |

0 of 22,920 requests failed. Database search alone, without HTTP: 0.2 ms (SQLite) and 10 ms (PostgreSQL) for a street with 5 hazards.

**Speed limit:** about 275 rider searches a second on SQLite and 117 on PostgreSQL, using about one processor core. At one question every 2 seconds that is roughly 550 or 230 riders at the same time, on this laptop, with nothing in reserve.

**Backend memory:** 57 MB idle and 64 MB at most with SQLite; 89 and 99 MB with PostgreSQL.

## What was made faster

SQLite, one run before and three after:

| | Before | After |
|---|---|---|
| Rider search, 1,200 hazards in one place | 783 ms | 136 ms |
| New event | 40.8 ms | 12.9 ms |
| Dashboard: 100 closed events | 76.4 ms | 33.5 ms |

The first gain comes from comparing only neighbouring reports. The others come from three SQLite indexes for the clean-up; PostgreSQL already had similar ones.

## Pages (desktop Chrome)

| Measurement | Result |
|---|---|
| Report to announcement, 40 measurements | median 1.3 s, P95 2.1 s, maximum 2.2 s |
| Questions to the server | 5 in 10 s, as designed |
| 200 hazards on the map and in the list | longest pause 58 ms in four runs of 10 s |

The delay is mostly the 2 seconds between two questions, so WebSockets are still not needed on a good network. A phone will be slower and was not measured.

## Memory over time

**NOT COMPLETED.** The target (less than 20 MB growth between minute 5 and minute 30) is neither met nor missed.

| Run | Planned | Reached | Why it ended | Failed requests |
|---|---|---|---|---|
| 1 | 30 min | 3.5 min | laptop memory 91.2 %, limit 90 % | 0 of 416 |
| 2 | 30 min | 20.2 min | laptop memory 90.8 %, limit 90 % | 0 of 2,360 |

In run 2 the backend went from 56 MB after 5 minutes to 34 to 53 MB at the end, and the node from 88 to 70 MB. **This does not prove that nothing leaks:** Windows takes memory away from programs when it runs short, which hides growth. The backend used 2 % of a processor core and the node 86 %.

The run should be repeated with other programs closed: `scripts/measure_memory.py --minutes 30`.

## Limits of these figures

- **The laptop's own state matters a lot.** The same demo needed 20 ms for a picture in the morning and 46 to 53 ms in the afternoon, when other programs filled the memory. The program from before this phase was just as slow then, so the changes are not the cause. Small differences between two runs mean nothing.
- Everything ran on one computer without a real network.
- The figure for riders is calculated, not tested: at most 8 callers were used.
- Growth over days was not tested.
