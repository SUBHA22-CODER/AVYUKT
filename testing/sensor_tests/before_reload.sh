#!/bin/bash
# All conditions for loading AVYUKT's sensor sketch again. Changes nothing on the chip; the
# last check reads its flash memory, which restarts the microcontroller. Run on the UNO Q.
idle="$HOME/avyukt-test/check/idle-samsung.csv"
app="$HOME/ArduinoApps/avyukt-sensors"
upload="$HOME/.arduino15/packages/arduino/hardware/zephyr/1.1.0/variants/arduino_uno_q_stm32u585xx/flash_sketch.cfg"
stop() { echo "STOP: $1"; exit 1; }

python3 - "$idle" <<'P' || stop "the idle hour did not pass"
import statistics, sys
from datetime import datetime
from pathlib import Path
lines = Path(sys.argv[1]).read_text().splitlines()
rows = [x.split(",") for x in lines if x[:2] == "20"]
times = [datetime.fromisoformat(r[0]) for r in rows]
gaps = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
heat, busy = [float(r[2]) for r in rows], [float(r[3]) for r in rows]
memory = [int(r[5]) for r in rows]
boot = Path("/proc/sys/kernel/random/boot_id").read_text()[:8]
print("idle:", lines[-1])
print(f"idle: {len(rows)} samples over {(times[-1] - times[0]).total_seconds() / 60:.1f} min, "
      f"longest gap {max(gaps):.0f} s, kernel messages {sum('KERNEL' in x for x in lines)}")
print(f"idle: chip {min(heat)} / {statistics.median(heat)} / {max(heat)} C, processor median "
      f"{statistics.median(busy)} % max {max(busy)} %, memory {min(memory)} to {max(memory)} MB")
print("start number now:", boot)
good = ("result complete" in lines[-1] and lines[-1].endswith("boot " + boot)
        and lines[0].endswith("boot " + boot) and len(rows) >= 710 and max(gaps) <= 15
        and max(heat) < 50)
sys.exit(not good)
P
(cd ~/avyukt-test/mcu-backup-2026-12-24-1708 && sha256sum -c SHA256SUMS) || stop "firmware backup damaged"
[ "$(tr -d '\r' < "$app/sketch/sketch.ino" | sha256sum | cut -d' ' -f1)" = "e57ca03ed179dbc02eb89e68b6556f7ebb2e35abd9e81c7301a069c464c381cf" ] || stop "this is not the project's sketch"
[ "$(ls "$app/sketch" | tr '\n' ' ')" = "sketch.ino sketch.yaml " ] || stop "unexpected files beside the sketch"
[ "$(sha256sum < "$upload" | cut -d' ' -f1)" = "76cb37d4c6723d7ed56c755c9ccd94d6453d649b50ea62acdc087c2a328a0fe4" ] || stop "the upload script is not the one that was inspected"
echo "sketch and upload script are the inspected ones"
dpkg -l | sha256sum | cut -c1-16
echo "CONDITIONS MET, now read the chip (backup_mcu.sh) and compare (compare_base.py)"
