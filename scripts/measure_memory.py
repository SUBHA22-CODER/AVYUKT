"""Run backend and node at normal speed and see whether their memory keeps growing.

    python scripts/measure_memory.py --minutes 30

Plays the drawn demo clip again and again at 5 analysed pictures a second, with one
made-up rider and one dashboard asking every 2 seconds. Ends by itself after the given
time (60 minutes at most), or earlier if a process needs more than 500 MB, this
computer's memory is over 90 % full, or a process stops.
"""

import argparse
import json
import secrets
import statistics
import sys
import tempfile
import time
from pathlib import Path

import psutil
import run_demo
from run_demo import ROOT, call, python, wait_until_up

MAX_PROCESS_MB, MAX_MEMORY_PERCENT, WARM_UP_S, MAX_GROWTH_MB = 500, 90, 300, 20


def real(process):
    """On Windows a virtual environment starts the real program as a child."""
    process = psutil.Process(process.pid)
    return next(iter(process.children(recursive=True)), process)


def watch(base, watched, rider, admin, seconds):
    samples, failed, asked = [], 0, 0
    started = time.monotonic()
    for process in watched.values():
        process.cpu_percent()
    while (elapsed := time.monotonic() - started) < seconds:
        time.sleep(2)
        for path, body, token in (("/api/v1/events/nearby", rider, None),
                                  ("/api/v1/nodes", None, admin),
                                  ("/api/v1/events?status=active", None, admin),
                                  ("/api/v1/events?status=closed", None, admin)):
            asked += 1
            try:
                call(base + path, body, token)
            except OSError:
                failed += 1
        if len(samples) * 10 <= elapsed:
            sample = {"at_s": round(elapsed)}
            for name, process in watched.items():
                sample[name] = round(process.memory_info().rss / 1e6, 1)
                sample[f"{name}_cpu"] = process.cpu_percent()
            samples.append(sample)
            full = psutil.virtual_memory().percent
            if max(sample[n] for n in watched) > MAX_PROCESS_MB or full > MAX_MEMORY_PERCENT:
                return samples, asked, failed, f"memory limit reached (computer {full} %)"
    return samples, asked, failed, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutes", type=float, default=30)
    parser.add_argument("--port", type=int, default=8190)
    parser.add_argument("--json", type=Path, help="also write all samples to this file")
    args = parser.parse_args()
    if not 0 < args.minutes <= 60:
        parser.error("--minutes must be between 0 and 60")
    base = f"http://127.0.0.1:{args.port}"
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    processes = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        run_demo.WORK = Path(folder)  # so that a demo can run at the same time
        config = run_demo.prepare(base)
        rider = {"latitude": config["latitude"] + 0.005, "longitude": config["longitude"],
                 "accuracy_m": 8, "heading_deg": 180, "speed_mps": 14}
        try:
            processes.append(python(
                "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment", "--port",
                str(args.port), "--no-access-log", "--log-level", "warning", cwd="backend",
                AVYUKT_NODE_KEYS=f"{config['node_id']}={key}", AVYUKT_ADMIN_TOKEN=admin,
                AVYUKT_DATABASE=str(Path(folder) / "memory.db")))
            wait_until_up(base, processes[0])
            processes.append(python(
                "-m", "avyukt_edge.node", "--config", str(Path(folder) / "node.json"), "--file",
                str(ROOT / "clips/demo.avi"), "--loop", cwd="edge", AVYUKT_NODE_KEY=key))
            time.sleep(5)
            watched = {"backend": real(processes[0]), "node": real(processes[1])}
            try:
                samples, asked, failed, stopped = watch(
                    base, watched, rider, admin, args.minutes * 60)
            except psutil.NoSuchProcess:
                print("FAIL  a process stopped by itself")
                return 1
            [node] = call(f"{base}/api/v1/nodes", token=admin)["nodes"]
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                process.wait(timeout=10)
    result = {"minutes": args.minutes, "asked": asked, "failed": failed, "stopped": stopped,
              "processing_ms": [node["processing_ms_median"], node["processing_ms_p95"]],
              "samples": samples}
    if args.json:
        args.json.write_text(json.dumps(result))
    good = stopped is None and failed == 0
    print(f"{samples[-1]['at_s'] / 60:.1f} of {args.minutes} minutes, {asked} questions, "
          f"{failed} failed, stopped: {stopped}")
    print(f"Picture processing, median and P95: {result['processing_ms']} ms")
    for name in watched:
        settled = [s[name] for s in samples if s["at_s"] >= WARM_UP_S]
        cpu = statistics.median(s[f"{name}_cpu"] for s in samples[1:])
        line = f"{name}: CPU {cpu:.0f} % of one core"
        if len(settled) >= 12:
            # Averages of a minute, so that one moment does not decide.
            first, last = (statistics.mean(part) for part in (settled[:6], settled[-6:]))
            grown = last - first
            good &= grown < MAX_GROWTH_MB
            line += (f", {first:.1f} MB after 5 minutes, {last:.1f} MB at the end, "
                     f"{max(settled):.1f} MB at most, grown {grown:+.1f} MB")
        print(line)
    print("PASS" if good else "FAIL")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
