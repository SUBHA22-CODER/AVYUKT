#!/bin/sh
# Read-only check of the UNO Q. Starts, stops, flashes and changes nothing, and does
# not touch any I2C bus. Run from the laptop:
#   ssh -i KEY arduino@BOARD 'sh -s' < scripts/board/audit.sh
part() { printf '\n== %s\n' "$1"; }
part "time and board"; date -Is; tr -d '\0' < /proc/device-tree/model; echo
. /etc/os-release; echo "$PRETTY_NAME, kernel $(uname -r), $(uname -m)"
part "running since, load"; uptime -s; uptime
part "memory"; free -m
part "storage"; df -h / /home 2>/dev/null
part "temperature, thousandths of a degree"
for zone in /sys/class/thermal/thermal_zone*; do
  echo "$(cat "$zone/type" 2>/dev/null) $(cat "$zone/temp" 2>/dev/null)"; done
part "power supply as the system sees it"
for supply in /sys/class/power_supply/*; do [ -e "$supply" ] && echo "$supply" &&
  cat "$supply/uevent" 2>/dev/null; done
part "earlier starts"; journalctl --list-boots --no-pager 2>/dev/null | tail -8
part "messages about power or heat"
journalctl -k --no-pager 2>/dev/null | grep -iE 'under.?volt|brown|over.?current|thermal.*(crit|throttl)|watchdog|reset reason' | tail -15
part "Arduino software"
arduino-app-cli version 2>&1 | head -5
dpkg-query -W -f '${Package} ${Version}\n' 'arduino*' 2>/dev/null
find "$HOME/.arduino15/packages/arduino/hardware" /root/.arduino15 /var/lib/arduino* -maxdepth 3 -name '[0-9]*' 2>/dev/null
part "apps"; ls -la --time-style=long-iso "$HOME/ArduinoApps" 2>/dev/null
arduino-app-cli app list 2>&1 | head -20
part "sketches"
for sketch in "$HOME"/ArduinoApps/*/sketch/sketch.ino; do
  [ -e "$sketch" ] && sha256sum "$sketch" && head -4 "$sketch"; done
part "backups"; sha256sum "$HOME"/avyukt-test/mcu-backup/* 2>/dev/null
part "Linux side of the microcontroller link"; systemctl is-active arduino-router 2>&1
part "containers, names only"; docker ps --format '{{.Names}} {{.Status}}' 2>&1 | head
part "python"; python3 --version; ls "$HOME/avyukt-test" 2>/dev/null
part "end"
