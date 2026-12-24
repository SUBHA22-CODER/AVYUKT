#!/bin/bash
# Read-only idle baseline: one line every 10 s for 10 minutes. No load.
# hottest = hottest sensor inside the main chip. The BMP280 is not used for this.
echo "start number $(cat /proc/sys/kernel/random/boot_id | cut -c1-8), $(date -Is)"
echo "time uptime_s hottest_c cpu0_c cpu1_c busy_% clock_mhz available_mb"
heat() { for z in /sys/class/thermal/thermal_zone*; do echo "$(cat "$z/temp") $(cat "$z/type")"; done; }
read -r _ a b c d e f g h _ < /proc/stat; all=$((a+b+c+d+e+f+g+h)); idle=$((d+e))
for _ in $(seq 60); do
  sleep 10
  mhz=$(( $(cat /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq) / 1000 ))
  read -r _ a b c d e f g h _ < /proc/stat; all2=$((a+b+c+d+e+f+g+h)); idle2=$((d+e))
  busy=$(( 1000 * ((all2-all) - (idle2-idle)) / (all2-all) )); all=$all2; idle=$idle2
  t=$(heat)
  echo "$(date +%T) $(cut -d. -f1 /proc/uptime) $(sort -n <<< "$t" | tail -1 | cut -d' ' -f1) $(grep cpuss0 <<< "$t" | cut -d' ' -f1) $(grep cpuss1 <<< "$t" | cut -d' ' -f1) $((busy/10)).$((busy%10)) $mhz $(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
done
echo "end number $(cat /proc/sys/kernel/random/boot_id | cut -c1-8), $(date -Is)"
