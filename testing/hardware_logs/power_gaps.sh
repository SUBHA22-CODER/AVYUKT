#!/bin/bash
# Read-only. How long was the board without power before each start?
# The log's clock is wrong until the network time arrives, so the true start is worked out
# from the last log line: its time minus the seconds since the kernel started.
# The clock chip counts from zero after a full loss of power, so it also shows how long
# before the kernel the power returned.
python3 - <<'P'
import json, subprocess
from datetime import datetime, timezone
def lines(*a):
    return subprocess.run(["journalctl", "--no-pager", "-o", "json", *a], capture_output=True, text=True).stdout.splitlines()
boots = [b["boot_id"] for b in json.loads(subprocess.run(["journalctl", "--list-boots", "-o", "json"], capture_output=True, text=True).stdout)]
show = lambda s: datetime.fromtimestamp(s, timezone.utc).strftime("%d %H:%M:%S")
before = None
for b in boots:
    last = json.loads(lines("-b", b, "-n", "1")[-1])
    end = int(last["__REALTIME_TIMESTAMP"]) / 1e6
    start = end - int(last["__MONOTONIC_TIMESTAMP"]) / 1e6
    rtc = [json.loads(x)["MESSAGE"] for x in lines("-b", b, "-k", "-g", "setting system clock")]
    synced = len(lines("-b", b, "-u", "systemd-timesyncd", "-g", "Initial clock synchronization"))
    print("kernel start", show(start), "| last line", show(end), "| time synced", bool(synced),
          "| clock chip", rtc[0].split("(")[-1].strip(")") + " s" if rtc else "?",
          "| since the last line before:", f"{start - before:.0f} s" if before else "-")
    before = end
P
echo "== lines the 'faults' filter counted, this start and the one before"
for b in -1 0; do echo "start $b"; journalctl -b $b -k --no-pager | grep -iE 'kernel panic|Oops|BUG:|soft lockup|hard lockup|rcu.*stall|Unable to handle|Out of memory|I/O error|critical temperature' | cut -d' ' -f5- | cut -c1-150 | sort | uniq -c | sort -rn | head -12; done
echo "== lines the 'orderly end' filter counted, this start"
journalctl -b 0 --no-pager | grep -E 'systemd-shutdown|Reached target (shutdown|poweroff|reboot|umount)|The system will (reboot|power off)' | cut -c1-150 | head -6
echo "== USB-C port, standard files"
for f in /sys/class/typec/port0/*; do [ -f "$f" ] && [ -r "$f" ] && echo "$(basename "$f"): $(cat "$f" 2>/dev/null)"; done; ls /sys/class/typec/port0; cat /sys/class/usb_role/*/role
echo "== USB devices"; for d in /sys/bus/usb/devices/*; do [ -r "$d/product" ] && echo "$(basename "$d") $(cat "$d/product")"; done
echo "== last saved sensor reading before the loss"; tail -1 ~/avyukt-test/check/reaction.txt; stat -c '%y %n' ~/avyukt-test/check/reaction.txt
