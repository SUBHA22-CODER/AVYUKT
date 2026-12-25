# Real road footage, end to end

2026-12-25 IST. Recorded footage, replayed on the laptop. No live camera, no UNO Q, no real rider.

> **Can AVYUKT turn real road footage into a validated hazard event and display the correct warning on the laptop rider dashboard?**
>
> | Camera | Answer |
> |---|---|
> | **Fixed at the road** | **Yes, shown once.** A real stopped car was confirmed and the right simulated rider was warned. Position and rider were made up |
> | **On a motorcycle**, the owner's own video | **No.** 0 events. The video has no speed and is too dark |
>
> *Confirmed* means by AVYUKT's own rules. Accuracy was not measured: this is one stopped car and one counter-check.

## Part 1: fixed road camera

Two openly licensed videos from Wikimedia Commons, searched for because the owner's video cannot give an event. The first was **chosen because a car stands in it**. Each ran once through the complete chain, with a new PostgreSQL database. The lanes were marked by hand before the runs. No threshold or model was changed.

| | A: stopped car | B: counter-check |
|---|---|---|
| Shows | Night, infrared. A car stands on the roadway for the whole video | Day. Cars drive through, two are parked beside the lane |
| Title | *Traffic cameras capture the entire process of manhole cover theft* | *Road traffic – cobblestone road* |
| Licence stated there | Public domain | CC BY 3.0 |
| Length, picture | 147.2 s, 1280×720, 12.5 a second | 106.1 s, 1920×1080, 25 a second |
| SHA-256, unchanged | `ff42814f603d0292d05e86429dcbbd92c5c2c11041c06f22f955bcc7a64c4b8c` | `a022c1adc52d5693704fd695bf4c66c3b4571229409dc5eaedd3cac3046764b6` |
| Pictures analysed / skipped | 719 / 14 | 527 / 0 |
| Detections | 825 car, 6 person | 1235 car, 24 truck, 1 person |
| **Hazard events** | **1, confirmed** | **0** |
| **Riders warned** | **The one coming up behind** | **None** |
| Analysed a second | 4.9 | 5.0 |
| Arrival to result, mean / P95 | 38 / 33 ms | 24 / 46 ms |
| Processing, median / P95 | 16 / 28 ms | 17 / 29 ms |
| Processor (one core), memory | 37 %, 142 MB | 75 %, 183 MB |

What happened to the one event in A, "stationary obstruction, car", confidence 0.87 at the end:

| After the first event | State | Coming up behind | Other side | Already past |
|---|---|---|---|---|
| 0 s, the car had stood 5 s | Candidate | Rejected: not confirmed | Rejected | Rejected |
| 10 s, it had stood 15 s | Confirmed | **Alert**: "Caution. Possible stationary obstruction ahead." | Rejected | Rejected |
| Every 15 s | Renewed | Updated | | |
| 191 s, a minute after the last sighting | Expired | Expired | | |

The confidence is the detector's score times how often the car was found. It is not a probability.

**Not tested here:**

- Reduced visibility: a fixed camera needs a clear-weather reference picture. It said "unknown".
- Queue suppression: there was no queue.
- Whether the car in A disturbed any traffic. It stood at the edge of the roadway, and the whole roadway was marked as lane.

Run it again: `scripts/run_road_test.py VIDEO --camera testing/footage_tests/fixed-camera-stopped-car.json` (or `fixed-camera-passing-cars.json`).

## Part 2: the owner's motorcycle video

### Why there was no event

| Kind of event | What stopped it |
|---|---|
| Stopped vehicle | The video has **no speed**. The camera itself moves, so without its speed a parked and a moving vehicle look alike. All 312 judgements were "uncertain, speed not known" |
| Reduced visibility | Too dark to judge in 122 of 182 pictures. 21 were judged, all as clear |

Two more locks would have stopped a warning even with speed:

- The camera's height and angle were not measured, so every hazard stays a *candidate*. Riders are only warned of *confirmed* ones.
- Without a position, an event cannot be matched to a rider.

**Extra check, with invented speeds:** nine offline replays, without speed and with steady speeds of 2, 3, 4, 5, 6, 8, 10 and 12 m/s. No object was judged stationary in any of them. So adding made-up GPS would not have given an event either. The real speed is unknown and was surely not steady.

No threshold or model was changed.

### Input

The only road video of the owner. The others in the project were drawn.

| | |
|---|---|
| File | `WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4`, already compressed by WhatsApp |
| Length, size | 37.86 s, 1136 pictures, 7,773,842 bytes |
| Picture | 478×850, upright, 30.0 pictures a second |
| SHA-256 | `fa94cf39980122736204d835e2013379408c10fe9d8d21b0ba93223dbf3bd700`, the same before and after |
| Shows | Night ride through a narrow street: people, motorcycles, rickshaws, a parked vehicle |
| GPS, speed | None |

### What ran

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

| Outcome | Motorcycle video | Stopped car, Part 1 |
|---|---|---|
| Alert | None | Yes |
| Rejected | None | Yes, with the reason |
| Updated | None | Yes |
| Expired | None | Yes |

Screenshots: `clips/road-test-car/road-alert.png` (the warning), `clips/road-test-passing/`, and `clips/road-test-3/` for the motorcycle video. They stay on the laptop and out of Git.

## Measured on the motorcycle video, laptop only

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
| Hazard event from real footage, fixed camera | PASSED |
| Only the right simulated rider warned | PASSED |
| No false hazard from passing and parked cars, one video | PASSED |
| **Hazard event from real footage, motorcycle camera** | **FAILED** |

## What a motorcycle video needs

Not a guarantee, but without these a motorcycle camera cannot confirm a hazard:

1. A real stopped vehicle in the path, in daylight or good light.
2. Filmed sideways, phone fixed to the motorcycle, nobody operating it while riding.
3. GPSLogger running on the ride, once a second.
4. At the start, a clock with seconds in the picture, to match GPS and video.
5. Height, angle and horizon of the camera measured, see [MOTORCYCLE_SENSOR_CALIBRATION.md](../../docs/MOTORCYCLE_SENSOR_CALIBRATION.md).

Not on a busy road, and only with a vehicle that is parked there anyway.

## Later: warning "close ahead" on the motorcycle video

The page now warns this rider of what is large and in the middle of the picture. It needs no speed. It is **experimental**, makes no hazard event and warns no other rider.

- The rule was adjusted on this same video: the motorcycle's own mirror was first taken for a car ahead, so a rule against that was added. The video is therefore no independent test.
- Ten pictures in which something was marked were looked at. A dog, people, two motorcycles and a parked three-wheeler were really there. One extra box, "bicycle", was wrong.
- One person was announced as "car", because a box keeps the name it had most often. The page now shows the name from the latest picture.
- At 28.9 s an oncoming motorcycle with glaring headlights is announced as "car". That is the detector's own mistake and remains.
- Objects that were missed were not counted. **The accuracy is not measured.**

## Tests of the program after the last change

| | |
|---|---|
| Camera program | 425 of 425 passed |
| Backend | 417 of 417 passed |
| Scripts, with the phone connection | 119 of 119 passed |
| Event delivery | 56 of 56 passed in the last run |
| Page logic | 45 of 45 passed |
| All pages in a real browser | 44 of 44 passed |

Run in parts on one laptop, 25 December 2026. After the backend and script runs only the text of the banner and browser tests were changed.

Earlier the same day the delivery tests failed twice, each time in one test:

- *Lost database connections:* the test cut the connection without end. On the busy laptop that took 600 s, and 9 events reached their limit of ten minutes. The test now stops cutting after 60 connections and checks that nothing expired.
- *Node killed while sending:* a waiting time ran out once. The cause was not found. It passed in three repeats and in the last full run.

**A real phone** with IP Webcam was then connected on the page `/admin/live`: 1280×720, 5.0 pictures a second analysed, 4 of 868 skipped, about 0.17 s delay, measured over three minutes on the laptop. The picture was very dark. No hazard was confirmed with it, and its detections were not checked. Disconnecting and a wrong password were tested with a pretend phone only.

**The real sensors** of the UNO Q reached the dashboard the same day: 25.3 °C, 1013.7 hPa, and light that changed from 3 to 391 lx.
