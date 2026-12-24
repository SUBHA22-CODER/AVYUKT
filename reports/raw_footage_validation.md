# Raw footage validation

- **Kind of test:** offline replay on a laptop, 2026-12-24T22:50:39+05:30. This is not a test of the UNO Q, the phone's stream or a ride.
- **Camera:** moving. **Pictures a second:** 5. **Detector:** yolox_nano, smallest score counted 0.35. Normal settings, nothing was tuned to this footage.
- **Mounting:** The phone was held by a passenger. This is an early visual check. It says nothing about the camera on the motorcycle: height, direction and vibration are different.
- **Camera place, ASSUMED:** hfov_deg 65, height_m 1.2, horizon 0.42. Speed: not available.
- Because the place was not measured, distances are doubtful and every hazard stays a *candidate*.
- Everything below is **program output** unless it says *label*.

## Videos

### WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4: PROCESSED

| | |
|---|---|
| Length, picture | 37.8 s, 478×850, rotation mark 0° |
| Frames read, analysed | 1136 of 1136, 190 |
| Damage | no damage found |
| Camera health | ONLINE 188, UNDEREXPOSED 2 |
| Visibility | UNKNOWN 170, CLEAR 20 |
| Events | none; 0 updates, 0 possible duplicates |
| Decisions, once per object and frame | UNCERTAIN 366 |
| Reasons | NO_SPEED 366 |
| Camera movement | measured in 91% of frames; horizon shift P95 121.0 px, roll between frames P95 1.9° |
| Speed known | 0% |
| Telemetry | none |
| Processing | 59.8 ms mean, 57.0 median, 72.9 P95; 16.7 pictures a second |
| CPU, memory | 260 % of one core, 140 MB, including decoding and drawing |

| Detected | Count | Score P5 | Median | P95 |
|---|---|---|---|---|
| bus | 2 | 0.538 | 0.594 | 0.649 |
| car | 36 | 0.362 | 0.495 | 0.805 |
| dog | 2 | 0.379 | 0.465 | 0.55 |
| motorcycle | 15 | 0.406 | 0.489 | 0.651 |
| person | 130 | 0.375 | 0.537 | 0.818 |

## Compared with labels

**Accuracy was not measured**, because there are no labels made by a person. False alarms and missed hazards are unknown.

## Scenarios

NOT TESTED means that no label names this scenario.

| Scenario | Frames | Visibility | Detections per frame | Events |
|---|---|---|---|---|
| normal daytime | NOT TESTED | | | |
| heavy traffic | NOT TESTED | | | |
| parked vehicles | NOT TESTED | | | |
| stationary obstruction | NOT TESTED | | | |
| shadows | NOT TESTED | | | |
| sun or glare | NOT TESTED | | | |
| low light | NOT TESTED | | | |
| motion blur | NOT TESTED | | | |
| reduced visibility | NOT TESTED | | | |

## Problems and what to do

- WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4: upright picture. *Film sideways. In an upright picture the angle of view and the horizon differ, so distances are wrong.*
- WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4: 366 sightings could not be judged without speed, so no stopped vehicle can be reported. *Record the position with the video and pass --telemetry, or use --camera fixed if the camera stood still.*
- WhatsApp Video 2026-12-24 at 22.44.20 (1).mp4: visibility UNKNOWN in 170 of 190 frames (COLLECTING_SAMPLES 21, TOO_DARK 126, GLARE 6, HORIZON_NOT_IN_VIEW 15, CAMERA_UNDEREXPOSED 2). *Look at these frames in the annotated video.*

## Not covered by the program

- Rocks, fallen trees, potholes and other debris: the detector does not know them.
- Visibility in metres.
