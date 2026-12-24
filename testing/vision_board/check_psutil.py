"""Compare psutil's processor and memory values with the kernel's own. Reads only, 5 s."""

import time
from pathlib import Path

import psutil


def kernel():
    values = [int(v) for v in Path("/proc/stat").read_text().split("\n")[0].split()[1:9]]
    return sum(values), values[3] + values[4]  # all time, idle and waiting


psutil.cpu_percent()
total, idle = kernel()
time.sleep(5)
reported = psutil.cpu_percent()
total2, idle2 = kernel()
print(f"processor over 5 s: psutil {reported} %, kernel "
      f"{100 * (1 - (idle2 - idle) / (total2 - total)):.1f} %")
info = dict(line.split(":") for line in Path("/proc/meminfo").read_text().splitlines())
print(f"memory available: psutil {psutil.virtual_memory().available // 1024} kB, "
      f"kernel {info['MemAvailable'].strip()}")
print(f"processor time since the start: {psutil.cpu_times()}")
