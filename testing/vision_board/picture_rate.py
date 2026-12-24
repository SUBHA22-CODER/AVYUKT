"""SIMULATED rides: are stopped vehicles still recognised with fewer pictures a second?"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
import evaluate_vision as ev  # noqa: E402


def ride(job):
    ev.FPS = job[0]
    return ev.ride(job[1:])


def main():
    seeds = 4
    for fps in (5, 4, 3, 2):
        jobs = [(fps, c, s, i) for c in ev.CONDITIONS for s in ev.SCENES for i in range(seeds)]
        with ProcessPoolExecutor(5) as pool:
            rides = list(pool.map(ride, jobs))
        stopped = [r for r in rides if r[1] == "stopped"]
        at = sorted(d for r in stopped for d, _ in r[2])
        print(f"{fps} pictures a second: {sum(bool(r[2]) for r in stopped)} of {len(stopped)} "
              f"stopped vehicles reported, median at {at[len(at) // 2] if at else 0:.0f} m; "
              f"{sum(bool(r[2]) for r in rides if r[1] != 'stopped')} of "
              f"{len(rides) - len(stopped)} others reported wrongly", flush=True)


if __name__ == "__main__":
    main()
