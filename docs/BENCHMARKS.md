# Benchmarks

> Newer laptop figures for the backend are in the [Phase 7 performance report](PHASE_7_PERFORMANCE_REPORT.md).

> **Caveat:** There are **no real-road accuracy metrics** (precision, recall, false-alarm rate) and **no Arduino UNO Q measurements** yet. The only performance numbers below come from a single run of the **drawn demo clip** on a developer laptop.

## Single Recorded Demo Run (Laptop Only, 2026-12-22)

Source: `scripts/run_demo.py` recorded in `docs/TESTING.md` (backend and edge node as separate processes on one machine; clip is a cutout vehicle from `samples/dog.jpg` placed on a drawn road with drawn fog).

| Metric | Value (single run) |
| :--- | :--- |
| Last observation to rider answer (3 alerts) | 0.1 – 0.4 s *(test rider polled every 0.4 s; web app polls every 2 s, so add up to 2 s)* |
| Vehicle stop to first confirmed alert | ~17 s *(15 s is configured confirmation dwell)* |
| Per-frame processing time, median / P95 | 16.1 ms / 20.2 ms |
| Node process CPU (single core basis) | 73.4 % |
| Node process RSS memory | 84.0 MB |
| Received FPS (demo clip) | 10.0 fps *(5 fps analysed)* |
| Publish failures | 0 |
| Detector confidence on staged cutout | ~0.691 *(varied down to ~0.2 at other sizes)* |

**Environment:** Windows 11 laptop, 16 logical processors, Python 3.11, `yolox_nano.onnx` at 416 px on CPU, 640×360 MJPEG AVI clip at 10 fps.

## Re-verified Video Replay Check (2026-12-23)

Command: `.venv\Scripts\python -m avyukt_edge.check_camera --file ..\clips\demo.avi` (run from `edge/`, health/reader replay only, no detector):
- `sampled_frames`: 380
- `last_sample_s`: 75.8
- `malformed_frames`: 0
- `samples_per_state`: `{"ONLINE": 380}`

## Not Yet Measured

- **Arduino UNO Q (`ABX00162`)** median/P95 inference latency (target: P95 well below 200 ms for 5 fps sampling), RAM footprint, and thermal throttling over ≥ 30 minutes.
- **Real phone camera stream** (MJPEG/RTSP) jitter, dropped frames, reconnect latency, and bandwidth usage.
- **Detection accuracy** (precision, recall, false positives per hour) on labelled real-world clear, fog, rain, dusk, night, glare, queue, shoulder, and stationary-vehicle footage.
- **End-to-end cellular/Wi-Fi latency** from roadside node to a rider's smartphone over HTTPS.
