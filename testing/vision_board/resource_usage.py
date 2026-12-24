"""Memory, processor and temperature of a run. Standard library only; Linux gives most."""

import time
from pathlib import Path


class Watch:
    def __init__(self):
        self.cpu, self.next = time.process_time(), 0.0
        self.zones = sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
        self.clocks = sorted(Path("/sys/devices/system/cpu").glob("cpu*/cpufreq/scaling_cur_freq"))
        self.heat, self.mhz = [], []

    def look(self):
        if time.monotonic() < self.next:
            return
        self.next = time.monotonic() + 1
        if self.zones:
            self.heat.append(max(int(z.read_text()) for z in self.zones) / 1000)
        if self.clocks:
            self.mhz.append(max(int(c.read_text()) for c in self.clocks) // 1000)

    def summary(self, wall):
        result = {"cpu_percent_of_one_core": round(100 * (time.process_time() - self.cpu) / wall)}
        status = Path("/proc/self/status")
        if status.exists():
            peak = [x for x in status.read_text().splitlines() if x.startswith("VmHWM")][0]
            result["memory_peak_mb"] = round(int(peak.split()[1]) / 1000)
        if self.heat:
            result["hottest_c"] = {"start": self.heat[0], "max": max(self.heat),
                                   "end": self.heat[-1]}
        if self.mhz:
            result["clock_mhz"] = {"min": min(self.mhz), "max": max(self.mhz)}
        return result
