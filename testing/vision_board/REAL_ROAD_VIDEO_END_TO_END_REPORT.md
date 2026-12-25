# Real road footage, end to end

2026-12-25 IST. Recorded footage, replayed on the laptop. No live camera, no UNO Q, no real rider.

> **Can AVYUKT turn real road footage into a validated hazard event and display the correct warning on the laptop rider dashboard?**
>
> **No, not with this footage.** Every stage ran, but the video led to 0 events and 0 warnings. A real hazard warning from real footage has never been shown.

## Why there was no event

| Kind of event | What stopped it |
|---|---|
| Stopped vehicle | The video has **no speed**. The camera itself moves, so without its speed a parked and a moving vehicle look alike. All 312 judgements were "uncertain, speed not known" |
| Reduced visibility | Too dark to judge in 122 of 182 pictures. 21 were judged, all as clear |

Two more locks would have stopped a warning even with speed:

- The camera's height and angle were not measured, so every hazard stays a *candidate*. Riders are only warned of *confirmed* ones.
- Without a position, an event cannot be matched to a rider.

**Extra check, with invented speeds:** nine offline replays, without speed and with steady speeds of 2, 3, 4, 5, 6, 8, 10 and 12 m/s. No object was judged stationary in any of them. So adding made-up GPS would not have given an event either. The real speed is unknown and was surely not steady.

No threshold or model was changed.

## Input

The only real road video in the project. The others are drawn.

| | |
|---|---|
| File | `WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4`, already compressed by WhatsApp |
| Length, size | 37.86 s, 1136 pictures, 7,773,842 bytes |
| Picture | 478×850, upright, 30.0 pictures a second |
| SHA-256 | `fa94cf39980122736204d835e2013379408c10fe9d8d21b0ba93223dbf3bd700`, the same before and after |
| Shows | Night ride through a narrow street: people, motorcycles, rickshaws, a parked vehicle |
| GPS, speed | None |

## What ran

`scripts/run_road_test.py`: the normal camera program, backend and a new PostgreSQL database, on the laptop. One pass, in real time, 5 pictures a second wanted.

| Stage | Result |
|---|---|
| Reading, camera health | Ran. 174 online, 8 underexposed |
| Visibility | Ran. 161 unknown, 21 clear |
| Detection, YOLOX-nano | Ran. 175 detections with a score of at least 0.35 |
| Tracking | Ran. 312 sightings followed |
| Stationary check | Ran, always "uncertain" |
| Path (lane) check, queue suppression | **Not reached**: they need an object judged stationary |
| Event generation | Nothing to send |
| FastAPI, PostgreSQL | Ran. Heartbeats stored, 0 hazard events |
| Matching for the rider | Asked 57 times, 0 hazards returned |
| Rider dashboard | Ran. Showed "No hazards reported" and why |

A camera on a motorcycle uses "is it in the bike's path" instead of a marked lane.

## Rider dashboard

New page `/replay`: video with boxes, picture number and time, visibility, events with confidence, position, direction and expiry, the warning, the decisions, speed and delay. It says at the top that the footage is recorded and the rider simulated. It uses the existing matching and warning logic. The laptop's simulated rider can come up behind the hazard, be past it, or be on the other side.

**In step with the video.** The original video plays at normal speed, 1.5 s after the camera program read it, so that each result is ready when its picture appears. Measured over 48 s on the laptop: 29.2 pictures a second, at real-time speed. The browser's picture matched the analysed one best without any shift. AVYUKT still analyses only about 5 pictures a second, so boxes change 5 times a second. If a result comes too late, no box is drawn at that moment.

| Outcome | With this footage | In the browser test, with made-up events |
|---|---|---|
| Alert | None | Shown correctly |
| Rejected | None | Shown correctly, with the reason |
| Updated | None | Shown correctly |
| Expired | None | Shown correctly |

Screenshots: `road-5s.png`, `road-15s.png`, `road-28s.png`, `road-end.png` in `clips/road-test/`. They stay on the laptop and out of Git, because they show people.

## Measured, laptop only

| | Run 1 | Run 2 | Run 3, video in step |
|---|---|---|---|
| Pictures analysed | 188 | 182 | 184 |
| Skipped, too late | 1 | 7 | 5 |
| Detections: person, car, motorcycle, dog, bus, truck | 126, 37, 11, 1, 2, 0 | 126, 37, 9, 2, 1, 0 | 123, 25, 18, 1, 1, 1 |
| Candidates, confirmed, events, warnings | 0 | 0 | 0 |
| Analysed a second | 5.0 | 4.8 | 4.9 |
| Arrival to result, mean | 276 ms | 312 ms | 321 ms |
| Arrival to result, P95 | 797 ms | 968 ms | 888 ms |
| Processing alone, median / P95 | 118 / 237 ms | 125 / 279 ms | not noted |
| Processor, 100 % is one core | 106 % | 110 % | 113 % |
| Memory, highest | 131 MB | 131 MB | 130 MB |

- The numbers in the other sections are from run 2.
- The runs differ, because each analyses slightly different pictures.
- Two other video programs ran during run 1, none during run 2, one during run 3. Run 2 was still not faster. The cause was not examined; the laptop's memory was about 90 % full with other programs.
- Of the 1136 pictures about one in six is analysed. That is the setting, not a loss.
- **Accuracy was not measured**, there are no labels. One visible mistake: at 28 s an oncoming motorcycle and a cycle rickshaw are both called "car".

## Checks

| Check | |
|---|---|
| Original file unchanged | PASSED |
| Video, boxes and numbers shown on the page, no page errors | PASSED |
| Backend refuses the picture without the token | PASSED |
| Nothing invented: no event, so no warning | PASSED |
| **Hazard event from real footage** | **FAILED** |
| **Warning to the simulated rider from real footage** | **FAILED** |

The dashboard was running after the test, but was stopped soon after, because the laptop was short of memory. Start it with the command in [PHONE_SETUP.md](../../docs/PHONE_SETUP.md), adding `--replay VIDEO`.

## What footage could answer the question

Not a guarantee, but without these it cannot work:

1. A real stopped vehicle in the path, in daylight or good light.
2. Filmed sideways, phone fixed to the motorcycle, nobody operating it while riding.
3. GPSLogger running on the ride, once a second.
4. At the start, a clock with seconds in the picture, to match GPS and video.
5. Height, angle and horizon of the camera measured, see [MOTORCYCLE_SENSOR_CALIBRATION.md](../../docs/MOTORCYCLE_SENSOR_CALIBRATION.md).

Not on a busy road, and only with a vehicle that is parked there anyway.
