#!/bin/bash
# Read the microcontroller's whole flash memory (2 MB) into a file. Writes nothing to the
# chip, but restarts the sketch that is on it. Run on the UNO Q:
#   ssh -i KEY arduino@BOARD 'bash -s' < testing/hardware_logs/backup_mcu.sh
folder="$HOME/avyukt-test/mcu-backup-$(date +%Y-%m-%d-%H%M)"
mkdir -p "$folder"
cd "$folder" || exit 1
timeout 400 /opt/openocd/bin/openocd -s /opt/openocd/share/openocd/scripts -s /opt/openocd \
  -f openocd_gpiod.cfg \
  -c "init; halt; dump_image $folder/flash_2M.bin 0x08000000 0x200000; reset run; mww 0xE000EDF0 0xA05F0000; shutdown" \
  > openocd.txt 2>&1
echo "openocd exit $?"
stat -c '%n %s bytes' flash_2M.bin
sha256sum flash_2M.bin | tee SHA256SUMS
echo "Next: testing/hardware_logs/compare_base.py says whether a sketch upload is safe"
