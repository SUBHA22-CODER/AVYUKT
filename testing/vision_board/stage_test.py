"""One controlled step of the vision load test on the UNO Q, with the real camera program.

    python stage_test.py 1 VIDEO MODEL --results DIR --owner-present

Step 1 lasts 2 minutes, step 2 lasts 5, step 3 lasts 10. A step starts only if the one
before it passed and the chip is below 45 °C. It never goes on to the next step by itself.
RECORDED footage is played in real time, in a loop. This is not a live camera. Nothing is
sent over the network. One line a second is forced to storage, so a sudden loss of power
keeps the values up to that second. The rules that stop the test are in trouble().
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "hardware_logs"), str(HERE.parents[1] / "edge")]
from avyukt_edge.camera import VideoFileSource  # noqa: E402
from avyukt_edge.node import Node, NodeConfig  # noqa: E402
from idle_monitor import ALARM, CLOCK, NOISE, ZONES, sensor  # noqa: E402

MINUTES = {1: 2, 2: 5, 3: 10}
START_BELOW_C, STOP_AT_C, FAST_RISE_C = 45, 70, 15
MIN_CLOCK_MHZ, MIN_MEMORY_MB, STUCK_S = 1900, 500, 10
BOOT = Path("/proc/sys/kernel/random/boot_id")


def trouble(rows, kernel):
    """Why the test must stop now, or None. One row a second, the newest last."""
    now = rows[-1]
    heat = now["hottest_c"]
    if heat is not None:
        if heat >= STOP_AT_C:
            return f"temperature {heat} C"
        before = rows[-11]["hottest_c"] if len(rows) > 10 else None
        if before is not None and heat - before > FAST_RISE_C:
            return f"{heat - before:.0f} C warmer in 10 s"
    clocks = [r["clock_mhz"] for r in rows[-10:] if r["clock_mhz"] is not None]
    if len(rows) >= 20 and len(clocks) == 10 and statistics.median(clocks) < MIN_CLOCK_MHZ:
        return f"clock fell to {statistics.median(clocks):.0f} MHz"
    if now["available_mb"] is not None and now["available_mb"] < MIN_MEMORY_MB:
        return f"only {now['available_mb']} MB of memory left"
    for line in kernel:
        if ALARM.search(line) and not NOISE.search(line):
            return f"kernel message: {line[:120]}"
    return None


def unlocks_next(summary):
    """A shortened trial or a stopped step does not unlock the next one."""
    return (summary["result"] == "PASSED"
            and summary["planned_seconds"] >= MINUTES[summary["step"]] * 60)


def hottest():
    return max(int(z.read_text()) for z in ZONES) / 1000 if ZONES else None


def spread(values):
    if not values:
        return None
    ordered = sorted(values)
    return {"median": round(statistics.median(ordered), 1),
            "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 1),
            "max": round(ordered[-1], 1)}


def kernel_lines(messages):
    if not BOOT.exists():
        return None
    process = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-o", "cat"],
                               stdout=subprocess.PIPE, text=True)
    threading.Thread(target=lambda: messages.extend(iter(process.stdout.readline, "")),
                     daemon=True).start()
    return process


def run(args, seconds, out):
    config = NodeConfig(
        "UNO-Q-TEST", None, None, "http://127.0.0.1", mode="mobile", camera_id="recorded",
        model=args.model, camera_measured=False, detector_runtime=args.runtime)
    sent, done, found, process_ms, age_ms, rows, messages = [], [], [], [], [], [], []

    def transport(path, payload):  # in place of the backend
        sent.append((path, payload))
        return 201

    node = Node(config, VideoFileSource(args.video, realtime=True, loop=True), transport)
    process, detect = node._pipeline.process, node._pipeline._detector.detect

    def timed_process(frame, health):
        began = time.perf_counter()
        process(frame, health)
        process_ms.append((time.perf_counter() - began) * 1000)
        age_ms.append((time.monotonic() - frame.timestamp) * 1000)
        done.append(time.monotonic())

    def counted_detect(image):
        result = detect(image)
        found.append(sum(d.score >= 0.35 for d in result))
        return result

    node._pipeline.process, node._pipeline._detector.detect = timed_process, counted_detect
    ended = {"reason": None}
    me, journal = psutil.Process(), kernel_lines(messages)
    began = time.monotonic()

    def watch():
        psutil.cpu_percent()
        me.cpu_percent()
        try:
            while ended["reason"] is None:
                time.sleep(max(0, began + len(rows) + 1 - time.monotonic()))
                now, count = time.monotonic(), len(done)
                rows.append({
                    "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "uptime_s": round(time.time() - psutil.boot_time()),
                    "hottest_c": hottest(),
                    "clock_mhz": int(CLOCK.read_text()) // 1000 if CLOCK.exists() else None,
                    "available_mb": psutil.virtual_memory().available // 2**20,
                    "all_cores_percent": psutil.cpu_percent(),
                    "program_percent_of_one_core": me.cpu_percent(),
                    "program_mb": round(me.memory_info().rss / 1e6),
                    "pictures": count, "last_ms": round(process_ms[-1]) if process_ms else None,
                    "sensors": sensor()})
                out.write(json.dumps(rows[-1]))
                reason = trouble(rows, messages)
                if reason is None and now - (done[-1] if done else began) > STUCK_S:
                    reason = f"no picture finished for {STUCK_S} s"
                if reason is None and now - began >= seconds:
                    reason = "complete"
                ended["reason"] = reason
        except Exception as error:  # without its watcher the test must not go on
            ended["reason"] = f"the watcher failed: {type(error).__name__}: {error}"
        node._reader.stop()

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        node.run()
    except Exception as error:
        ended["reason"] = f"camera program failed: {type(error).__name__}: {error}"
    ended["reason"] = ended["reason"] or "the camera program ended by itself"
    watcher.join(15)
    if journal:
        journal.terminate()
    wall = (done[-1] - began) if done else 0
    heat = [r["hottest_c"] for r in rows if r["hottest_c"] is not None]
    beats = [p for path, p in sent if "heartbeat" in path]
    return {
        "result": "PASSED" if ended["reason"] == "complete" else "STOPPED",
        "reason": ended["reason"], "seconds": round(time.monotonic() - began, 1),
        "runtime": args.runtime, "pictures": len(done),
        "pictures_per_second": round(len(done) / wall, 2) if wall else 0,
        "dropped_pictures": node._reader.dropped_frames,
        "processing_ms": spread(process_ms), "arrival_to_result_ms": spread(age_ms),
        "detections": sum(found), "events": len(sent) - len(beats), "heartbeats": len(beats),
        "all_cores_percent": spread([r["all_cores_percent"] for r in rows]),
        "program_peak_mb": max((r["program_mb"] for r in rows), default=None),
        "hottest_c": {"start": heat[0], "max": max(heat), "end": heat[-1]} if heat else None,
        "lowest_clock_mhz": min((r["clock_mhz"] for r in rows if r["clock_mhz"]), default=None),
        "sensor_readings_not_ok": sum(not r["sensors"].startswith("OK") for r in rows),
        "kernel_messages": [m.strip()[:160] for m in messages if not NOISE.search(m)][:20]}


class Log:
    def __init__(self, path):
        self.file = path.open("x", encoding="utf-8")

    def write(self, line):
        self.file.write(line + "\n")
        self.file.flush()
        os.fsync(self.file.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", type=int, choices=MINUTES)
    parser.add_argument("video", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--runtime", choices=("opencv", "onnxruntime"), default="opencv")
    parser.add_argument("--owner-present", action="store_true", help="agreed and there")
    parser.add_argument("--seconds", type=float, help="shorter, to try the program itself")
    args = parser.parse_args()
    if not args.owner_present:
        raise SystemExit("LOCKED: the owner must agree and be with the board")
    if args.step > 1:
        before = args.results / f"step{args.step - 1}-summary.json"
        if not (before.exists() and unlocks_next(json.loads(before.read_text()))):
            raise SystemExit(f"LOCKED: step {args.step - 1} has not passed")
    if hottest() is not None and hottest() >= START_BELOW_C:
        raise SystemExit(f"LOCKED: chip at {hottest()} C, wait until below {START_BELOW_C}")
    args.results.mkdir(parents=True, exist_ok=True)
    out = Log(args.results / f"step{args.step}.jsonl")
    boot = BOOT.read_text()[:8] if BOOT.exists() else None
    out.write(json.dumps({"step": args.step, "boot": boot, "video": "RECORDED, not live"}))
    seconds = args.seconds or MINUTES[args.step] * 60
    result = {"step": args.step, "planned_seconds": seconds, "boot": boot} | run(
        args, seconds, out)
    out.write(json.dumps(result))
    Log(args.results / f"step{args.step}-summary.json").write(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))
    return 0 if result["result"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
