#!/bin/bash
# Read-only look at power, heat and restarts on the UNO Q. Uses only logs and the kernel's
# standard files under /sys and /proc. No sudo, no load, no register access.
part() { printf '\n== %s\n' "$1"; }
part "time"; date -Is; uptime -s; uptime
part "starts, newest last"; journalctl --list-boots --no-pager
part "each start: clock at start, repair, orderly end, kernel faults"
for b in $(journalctl --list-boots --no-pager | awk '$1 ~ /^-?[0-9]+$/ {print $1}'); do
  k=$(journalctl -b "$b" -k --no-pager)
  echo "$b | $(grep -oE 'system clock to [^ ]+' <<< "$k" | head -1) | repair $(grep -c 'recovery required' <<< "$k") | orderly end $(journalctl -b "$b" --no-pager | grep -cE 'systemd-shutdown|Reached target (shutdown|poweroff|reboot|umount)|The system will (reboot|power off)') | faults $(grep -ciE 'kernel panic|Oops|BUG:|soft lockup|hard lockup|rcu.*stall|Unable to handle|Out of memory|I/O error|critical temperature' <<< "$k")"
done
part "previous start: kernel messages at warning level or above"
journalctl -b -1 -k -p warning --no-pager | cut -d' ' -f4- | cut -c1-170 | sort | uniq -c | sort -rn | head -40
part "previous start: last 12 kernel messages"; journalctl -b -1 -k --no-pager -n 12 | cut -c1-190
part "all starts: power, heat, watchdog, USB"
journalctl -k --no-pager --since "2026-12-23" | grep -iE 'under.?volt|brown.?out|over.?curr|uvlo|vbus|pd contract|sink|typec|tcpm|thermal.*(crit|hot|shutdown)|throttl|watchdog|usb .*(disconnect|new .*device)|role' | cut -d' ' -f3- | cut -c1-170 | sort | uniq -c | sort -rn | head -40
part "reason for the start, if the boot loader passes one on"
tr ' ' '\n' < /proc/cmdline | grep -iE 'reason|reset|pon|watchdog|panic'; ls /sys/fs/pstore 2>&1
part "crash records"; ls -la /var/crash /var/lib/systemd/pstore /var/lib/systemd/coredump 2>&1 | head
part "watchdog, status files only"; for w in /sys/class/watchdog/*; do echo "$w"; for f in identity state status bootstatus timeout; do [ -r "$w/$f" ] && echo "  $f $(cat "$w/$f")"; done; done
part "power supply, USB-C, hwmon, ADC interfaces"
ls /sys/class/power_supply /sys/class/typec /sys/class/usb_role /sys/class/usb_power_delivery 2>&1
for h in /sys/class/hwmon/hwmon*; do echo "$h $(cat "$h/name")"; ls "$h" | grep -E '_(input|label|crit|max)$' | tr '\n' ' '; echo; done
for d in /sys/bus/iio/devices/*; do [ -e "$d" ] && echo "$d $(cat "$d/name" 2>/dev/null)" && ls "$d" | grep -E '_(raw|input|label|scale)$' | tr '\n' ' ' && echo; done
part "thermal zones: value and limits, thousandths of a degree"
for z in /sys/class/thermal/thermal_zone*; do
  printf '%s %s' "$(cat "$z/type")" "$(cat "$z/temp")"
  for t in "$z"/trip_point_*_temp; do [ -r "$t" ] && printf ' | %s %s' "$(cat "${t%_temp}_type")" "$(cat "$t")"; done; echo; done
part "cooling devices in use"; for c in /sys/class/thermal/cooling_device*; do echo "$(cat "$c/type") $(cat "$c/cur_state") of $(cat "$c/max_state")"; done
part "processor clock"; for c in /sys/devices/system/cpu/cpufreq/policy*; do echo "$c now $(cat "$c/scaling_cur_freq") min $(cat "$c/scaling_min_freq") max $(cat "$c/scaling_max_freq") $(cat "$c/scaling_governor")"; done
part "memory, storage"; free -m; df -h / /home/arduino
part "time service"; timedatectl show -p NTPSynchronized -p TimeUSec 2>/dev/null
journalctl -b 0 --no-pager | grep -iE 'time (has been changed|jumped)|Initial clock sync|fake-hwclock|Clock (change|was)|System clock' | cut -c1-170 | head
