# Vision Evaluation: Moving Camera

- **Date:** 2026-12-24
- **Evidence so far:** simulated rides on a laptop. **No real road footage has been tested.**
- **Repeat it:** `python scripts/evaluate_vision.py` (about two minutes) and `python scripts/run_mobile_demo.py` (under a minute)

## Conclusion

The method for telling stopped vehicles from moving ones works in simulation. How well the detector sees vehicles from a motorcycle on real roads is **unknown**, so the system must not be used to warn real riders yet.

**Recommendation:** continue building the rest of the system, and treat real road footage as the condition for any claim about accuracy.

## Method

1. **Detect and follow** vehicles with YOLOX-nano and a tracker.
2. **Estimate distance** from two clues. The height of the box shows how distance changes. The point where the vehicle meets the road gives the scale.
3. **Compare** distance with how far the bike has travelled. A stopped vehicle gets closer by exactly that amount. One keeping pace does not get closer.
4. **Report** after two agreeing results in a row, if the vehicle is in the bike's path.

Without a known speed, or when the bike is standing, the answer is always "unknown".

## Results in simulation

### Stopped vehicles

Bike at 14 m/s (50 km/h), 5 frames per second. Detections are made up: 1.5 px error, 15% missed, a false box in 10% of frames. Three rides per case.

| Condition | Stopped vehicle reported | False events, 9 other rides |
|---|---|---|
| Clear, low light, night, light fog, dense fog, blurred | 3 of 3 each | 0 each |
| Strong shaking and leaning | 3 of 3 | 0 |
| Another vehicle close ahead | 3 of 3 | 0 |
| 30% of frames lost | 2 of 3 | 0 |

Total: 26 of 27 reported and 0 false events in 7.2 simulated minutes. Typically reported from 20 m, with a position error of at most 7 m. The other rides had a vehicle at the same speed, a slower one, or one parked beside the road.

The light and fog rows show only that image-based shake correction still works. They do **not** show that the detector sees vehicles in fog or at night.

### What goes wrong

| Problem | Measured effect |
|---|---|
| **Horizon setting is wrong** by 5 px (about 0.6°) | One way, vehicles at 5 m/s are reported as stopped in 7 to 18 of 20 rides. The other way, oncoming ones in the same path are, in 2 to 19 of 20 |
| **Vehicle crawling** at 2 m/s | Reported as stopped almost always |
| **Low frame rate** (40 rides each, 15% of frames lost) | At 14 m/s: 37 found at 5 frames/s, 37 at 3, only 18 at 2. At 22 m/s: 34, 12 and 6 |

So the camera angle must be set carefully after mounting, and the board needs **5 frames per second**, or at least 3 at city speeds. This has not been shown on the UNO Q.

### Real detector on a pasted photo

The only vehicle picture in the project is small and overexposed. Pasted into the drawn road, it was found in 12% of clear frames but 91% of blurred ones. That says something about this picture, not about real vehicles, and nothing was tuned to improve it.

### Visibility without a reference picture

| Condition | Result (12 rides each) |
|---|---|
| Clear, shaking, blurred, other vehicles, lost frames | CLEAR, all |
| Light fog | REDUCED, all |
| Dense fog | SEVERE, all |
| Low light, night | UNKNOWN, all |

The fog thresholds were chosen on the same simulated fog, so these results are expected to look good. Real fog, rain, glare and a dirty lens are untested.

**Headlight glare (added later, drawn pictures):** clear weather with a glowing lamp was called `SEVERE` fog in 20 of 80 cases. A glow is brighter than the sky, which fog never is, and has a soft outline, which a white vehicle has not. Such pictures now give `UNKNOWN`, and 5 of 80 are still `SEVERE`. The price: in dense fog with a glowing lamp, `SEVERE` is reported in 16 of 30 cases instead of 29, and the rest are `UNKNOWN`. A first version of this rule also mistook white vehicles for lamps; this evaluation showed it, and the rule was replaced.

`python scripts/evaluate_glare.py` repeats this for several limits. Results as SEVERE / REDUCED / UNKNOWN / CLEAR:

| Limit | Clear road with a lamp, 80 cases | Dense fog with a lamp, 30 cases |
|---|---|---|
| Check off | 20 / 14 / 37 / 9 | 29 / 0 / 1 / 0 |
| Area 0.01 | 4 / 13 / 54 / 9 | 13 / 0 / 17 / 0 |
| **Area 0.02, default** | 5 / 14 / 52 / 9 | 16 / 0 / 14 / 0 |
| Area 0.04 | 7 / 14 / 50 / 9 | 19 / 0 / 11 / 0 |
| Area 0.08 | 11 / 14 / 46 / 9 | 23 / 0 / 7 / 0 |
| Soft outline 0.5 | 5 / 14 / 52 / 9 | 16 / 0 / 14 / 0 |
| Soft outline 0.7 | 10 / 14 / 47 / 9 | 17 / 0 / 13 / 0 |

Fewer false alarms always cost more missed fog. `UNKNOWN` sends no fog warning, so each one in the last column is a missed warning. Even with the default, 19 of 80 clear roads are still called foggy. The limits can be changed, see [PHONE_SETUP.md](./PHONE_SETUP.md).

 The method does not work at night and says so.

## Techniques compared

| Question | Result | Decision |
|---|---|---|
| Distance from height only | A stopped car labelled "truck" was never found (0 of 30). A tall oncoming vehicle was called stopped in up to 30 of 30 | Rejected |
| Distance from road contact only | With strong shaking, a stopped truck was never found (0 of 30) | Rejected |
| Both combined | Stopped vehicles of all six sizes found, 30 of 30 | **Used** |
| Second pass for weak detections (ByteTrack's idea) | Vehicle followed in 152 frames instead of 106, identity changes 2 → 0, 0.04 ms more per frame | **Used** |
| Motion prediction in the tracker | On its own it lost a steady vehicle 62 times in 40 rides, against 1 without. Allowed only as an alternative match, it helps at 2 frames/s and makes little difference otherwise | **Used that way** |
| ONNX Runtime instead of OpenCV | Same labels, scores and boxes on 33 frames. 40 ms against 50 ms median, on a laptop | Both available |
| Visual odometry | Not built. The phone's speed is simpler and gives real units | Not needed now |

The first three rows are from a one-off test of 30 rides per case, made before the final decision rule. The script repeats the others, except the tracker's 40-ride comparison.

## Acceptance criteria

| Criterion | State |
|---|---|
| 2.1 Both runtimes agree | Met on a laptop |
| 2.2 Stopped car reported at 14 and 22 m/s, same speed never | Met in simulation |
| 2.3 No hazard without speed or while standing | Met |
| 2.4 Report with precision and recall by condition | Simulation only |
| 2.5 Precision and recall on real daytime clips | **Not met: no footage** |
| 2.6 Visibility on real clips | **Not met: no footage** |
| 2.7 Tracker adopted only if better | Met in simulation |
| 2.8 Dataset review | Met: [DATASETS.md](./DATASETS.md) |

## What is needed next

Footage from a phone on a motorcycle, with the phone's speed recorded, reviewed by a person who marks each stopped vehicle. KITTI is an alternative, but it is filmed from a car in Germany and downloading it requires registration.
