"""Watch the idle UNO Q. Reads only, standard library only, no load.

    python3 idle_monitor.py OUTPUT.csv --minutes 60

One line every 5 s, forced to storage once a minute. Ends early, with the reason, if the
chip gets too warm or the kernel reports a power, heat, USB or crash problem. A sudden
restart leaves the file without its last "END" line. Temperatures come from the main chip,
never from the BMP280.
"""

import argparse
import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ALARM = re.compile(r"under.?volt|brown.?out|over.?current|critical temp|thermal.*shutdown|throttl"
                   r"|panic|oops|lockup|out of memory|i/o error|usb.*(disconnect|error|fail)", re.I)
NOISE = re.compile(r"q6asm|q6routing|q6apm|snd|ASoC")  # sound driver chatter
SENSORS = Path.home() / "ArduinoApps/avyukt-sensors/data/sensors.json"
ZONES = sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
CLOCK = Path("/sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq")


def busy():
    v = [int(x) for x in Path("/proc/stat").read_text().split("\n")[0].split()[1:9]]
    return sum(v), v[3] + v[4]


def sensor():
    try:
        d = json.loads(SENSORS.read_text())
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(d["timestamp"])).total_seconds()
        if age > 15:
            return "NO_NEW_READING,,,"
        light = d.get("light") or {}
        return f"OK,{d.get('temperature_c')},{d.get('pressure_hpa')},{light.get('illuminance_lx')}"
    except (OSError, ValueError, KeyError) as error:
        return f"{type(error).__name__},,,"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output", type=Path)
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--every", type=float, default=5)
    parser.add_argument("--too-warm", type=float, default=50, help="°C, abnormal when idle")
    args = parser.parse_args()
    messages = []
    kernel = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-o", "cat"],
                              stdout=subprocess.PIPE, text=True)
    threading.Thread(target=lambda: messages.extend(iter(kernel.stdout.readline, "")),
                     daemon=True).start()
    seen, reason, count = 0, "complete", 0
    with args.output.open("x") as out:
        def write(line, force=False):
            print(line, file=out, flush=True)
            if force:
                os.fsync(out.fileno())

        write(f"# START {datetime.now(timezone.utc).isoformat()} "
              f"boot {Path('/proc/sys/kernel/random/boot_id').read_text()[:8]}")
        write("time,uptime_s,hottest_c,busy_percent,clock_mhz,available_mb,home_free_mb,"
              "sensors,air_c,pressure_hpa,light_lx", True)
        began, before = time.monotonic(), busy()
        while time.monotonic() - began < args.minutes * 60:
            count += 1
            time.sleep(max(0, began + count * args.every - time.monotonic()))
            now, up = busy(), float(Path("/proc/uptime").read_text().split()[0])
            load = 100 * (1 - (now[1] - before[1]) / max(now[0] - before[0], 1))
            before = now
            heat = max(int(z.read_text()) for z in ZONES) / 1000
            memory = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
            disk = os.statvfs(Path.home())
            write(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%S},{up:.0f},{heat},{load:.1f},"
                  f"{int(CLOCK.read_text()) // 1000},{int(memory[1]) // 1024},"
                  f"{disk.f_bavail * disk.f_frsize // 10**6},{sensor()}", count % 12 == 0)
            new, seen = messages[seen:], len(messages)
            for line in (m.strip() for m in new if not NOISE.search(m)):
                write(f"# KERNEL {line[:160]}")
                if ALARM.search(line):
                    reason = "kernel message"
            if heat >= args.too_warm:
                reason = f"too warm, {heat} C"
            if reason != "complete":
                break
        write(f"# END {datetime.now(timezone.utc).isoformat()} samples {count} result {reason} "
              f"boot {Path('/proc/sys/kernel/random/boot_id').read_text()[:8]}", True)
    kernel.terminate()


if __name__ == "__main__":
    main()
