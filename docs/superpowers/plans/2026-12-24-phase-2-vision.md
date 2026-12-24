# Phase 2: Vision Implementation Plan

> **For agentic workers:** use superpowers:executing-plans. Results go in `docs/VISION_EVALUATION.md`.

**Goal:** find out, with evidence, what a moving camera can detect, and build only what works.

**Spec:** `docs/SYSTEM_ARCHITECTURE.md` section 5, `docs/IMPLEMENTATION_PLAN.md` Phase 2.

## The idea to test

Plot an object's distance against the distance the bike has travelled. For a stationary object the
slope is -1. For a car keeping pace it is 0. This handles braking and accelerating without extra logic.

Distance can be estimated in two ways, and both are compared:

- **Road contact:** from how far below the horizon the object touches the road. Sensitive to pitching.
- **Known height:** from the usual height of a car, truck and so on. Not affected by pitching.

## Global constraints

- Simulated results are never called real-road accuracy.
- Unknown speed, a stopped bike or too little evidence gives `UNKNOWN`, never a warning.
- The fixed-camera pipeline and its tests stay as they are.
- KITTI needs the owner to register and accept its terms. It is not downloaded here.

## Tasks

1. `detection.py`: swappable runtime (`OpenCvRuntime`, `OrtRuntime`) and one NMS for both.
2. `edge/tests/road_sim.py`: rendered road with speed, shake, lean, fog, darkness, blur.
3. `tracking.py`: tracker with motion prediction and optional second pass for weak detections (ByteTrack's idea).
4. `motion.py`: camera shake from optical flow; distance estimates; the slope test.
5. `haze.py`: visibility without a reference picture.
6. `location.py`: speed, heading and position from a file, with age checks.
7. `mobile.py`: the mobile pipeline and its one-time events.
8. `scripts/evaluate_vision.py`: repeatable measurements, written to `docs/VISION_EVALUATION.md`.

## Review focus

1. Speed is old or missing. 2. Boxes cut off by the picture edge. 3. A vehicle beside, not in, the path.
4. Oncoming traffic. 5. Frames dropped or arriving unevenly.
