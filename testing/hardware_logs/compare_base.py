"""Would Arduino's upload rewrite the base firmware? Run on the UNO Q, reads files only:

    ssh -i KEY arduino@BOARD python3 - < testing/hardware_logs/compare_base.py

The upload checks the chip against the package's .elf file and rewrites the base firmware
if one byte differs. This makes the same comparison with the newest backup of the chip.
"""

import re
import struct
import sys
from pathlib import Path

package = Path.home() / ".arduino15/packages/arduino/hardware/zephyr/1.1.0"
name = "zephyr-arduino_uno_q_stm32u585xx"
backup = max(Path.home().glob("avyukt-test/mcu-backup-*/flash_2M.bin"),
             key=lambda path: path.stat().st_mtime)
chip = backup.read_bytes()
print("backup:", backup.parent.name, len(chip), "bytes")

for file in ("boards.txt", "platform.txt"):
    for line in (package / file).read_text().splitlines():
        if re.search(r"artifacts\.loader=|^unoq\.bootloader\.file", line):
            print(f"{file}: {line}")

elf = (package / "firmwares" / f"{name}.elf").read_bytes()
start, count = struct.unpack_from("<I", elf, 28)[0], struct.unpack_from("<H", elf, 44)[0]
different = compared = 0
for index in range(count):
    kind, offset, _, address, size = struct.unpack_from("<5I", elf, start + 32 * index)
    if kind != 1 or not size:
        continue
    at = address - 0x08000000
    wrong = [at + k for k in range(size) if chip[at + k] != elf[offset + k]]
    compared, different = compared + size, different + len(wrong)
    print(f"part at {address:#x}, {size} bytes, different at {[hex(w) for w in wrong[:8]]}")
print(f".elf: {compared} bytes compared, {different} different")

for label, path in (("package .bin", package / "firmwares" / f"{name}.bin"),
                    ("backup of 23 December", Path.home() / "avyukt-test/mcu-backup/loader.bin")):
    data = path.read_bytes()
    wrong = [k for k in range(len(data)) if data[k] != chip[k]]
    print(f"{label}: {len(data)} bytes, {len(wrong)} different",
          [(hex(k), f"chip {chip[k]:#x}", f"file {data[k]:#x}") for k in wrong[:4]])
print("SAFE: a sketch upload leaves the base firmware alone" if not different and compared
      else "STOP: a sketch upload would rewrite the base firmware")
sys.exit(bool(different or not compared))
