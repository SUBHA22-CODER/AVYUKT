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
| Report to announcement, 40 measurements | median 1.2 s, P95 2.1 s, maximum 2.2 s |
| Questions to the server | 5 in 10 s, as designed |
| 200 hazards on the map and in the list | longest pause 58 ms in four runs of 10 s |

The delay is mostly the 2 seconds between two questions, so WebSockets are still not needed on a good network. A phone will be slower and was not measured.

## Memory over time

**Completed and passed on 2026-12-24, 19:33 to 20:03, on commit `03b0422`.** Target: less than 20 MB growth between minute 5 and minute 30.

| | Minute 5 | End | Highest after minute 5 | Growth | CPU, one core |
|---|---|---|---|---|---|
| Backend | 41.7 MB | 32.4 MB | 53.1 MB | -9.3 MB | 2 % |
| Camera program | 79.5 MB | 67.6 MB | 81.5 MB | -11.9 MB | 81 % |

0 of 3,512 questions failed and nothing restarted. Processing took 32.7 ms median, 73.6 ms P95.

**Limits of this result:** it covers the fixed-camera program on a drawn clip on the laptop, not the motorcycle program and not the UNO Q. The laptop's memory was about 85 % full and other tests ran at the same time, so the P95 is higher than usual. Only memory held in RAM was recorded. Windows moves unused memory out of RAM when it is short, which may explain the falling numbers and could hide slow growth.

**Earlier attempts, not completed:**

| Run | Planned | Reached | Why it ended | Failed requests |
|---|---|---|---|---|
| 1 | 30 min | 3.5 min | laptop memory 91.2 %, limit 90 % | 0 of 416 |
| 2 | 30 min | 20.2 min | laptop memory 90.8 %, limit 90 % | 0 of 2,360 |

In run 2 the backend went from 56 MB after 5 minutes to 34 to 53 MB at the end, and the node from 88 to 70 MB. **This does not prove that nothing leaks:** Windows takes memory away from programs when it runs short, which hides growth. The backend used 2 % of a processor core and the node 86 %.

The run should be repeated with other programs closed: `scripts/measure_memory.py --minutes 30`.

### Memory against the amount of work (an extra check, not a replacement)

`scripts/check_memory_work.py`, each part run once on 24 December 2026 under normal laptop use. It reads two different figures. *Private memory* is what a program has reserved for itself; it stays counted when Windows moves it out of RAM, so growth is judged by it. *RAM in use* (resident memory) is what is in RAM at that moment, including parts shared with other programs. **All other memory figures of single programs in this report are RAM in use** and cannot be compared with private memory. Growth is counted from the end of batch 3 to the end of batch 10; 5 MB or more would have counted as growth, a limit chosen before the runs.

| Part | Work done | Time | Private memory, batch 3 to 10 | Growth of private memory | RAM in use, batch 3 to 10 | Laptop memory, highest |
|---|---|---|---|---|---|---|
| A, backend (SQLite) | 5,000 of 5,000 requests | 29.8 s | 43.75 to 44.32 MB | 0.57 MB | 58.72 to 59.31 MB | 87.6 % |
| B, camera program | 9,000 of 9,000 pictures | 470.2 s | 478.68 to 479.53 MB | 0.85 MB | 89.08 to 89.05 MB | 86.5 % |

No clear growth was found over this amount of work, and neither part stopped early. **This did not replace the 30-minute run**, which was completed later, see above. This check cannot show growth that depends on time. Part A used one connection, raised rate limits and no PostgreSQL. Part B left out the camera connection, the sending of events and heartbeats. After these runs one check was added to the script: it refuses a port that another program uses. The measuring was not changed.

The camera program reserves about 480 MB but keeps only about 89 MB in RAM. Why it reserves so much was not investigated; it matters for a small board. All samples are in `docs/evidence/`.

## Limits of these figures

- **The laptop's own state matters a lot.** The same demo needed 20 ms for a picture in the morning and 46 to 53 ms in the afternoon, when other programs filled the memory. The program from before this phase was just as slow then, so the changes are not the cause. Small differences between two runs mean nothing.
- Everything ran on one computer without a real network.
- The figure for riders is calculated, not tested: at most 8 callers were used.
- Growth over days was not tested.
