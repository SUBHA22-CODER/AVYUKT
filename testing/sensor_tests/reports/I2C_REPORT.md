# I²C bus and wiring

**Status: VERIFIED** (2026-12-24, 22:47 +05:30), by a scan on the real microcontroller.

| Question | Answer |
|---|---|
| Devices found | `0x23` (BH1750) and `0x76` (BMP280), nothing else ([output](../i2c_scan/2026-12-24-scan.txt)) |
| Conflict | None, the addresses differ |
| Bus | `Wire`, D20 SDA, D21 SCL. No Linux bus was scanned |
| Wiring | Works. Nothing was rewired |

**Command, on the board:** `arduino-app-cli app start --no-prepare --verbose ~/ArduinoApps/avyukt-i2c-scanner`, then `arduino-app-cli monitor`.

## Recovery audit before flashing

| Check | Result |
|---|---|
| What an upload writes | The sketch area from `0x08100000`. The base firmware only if it differs from the package's `.elf` file |
| Base firmware on the chip | Identical to that file: 0 of 265,460 bytes different, before the upload |
| Full backup | 2 MB, read before the upload, kept on the board and on the laptop. SHA-256 starts with `5dee21ec`. Restoring it was never tried |
| Way back | LED test app, proven on 2026-12-23 |

My first comparison said STOP. It used the package's `.bin` file, which differs from the `.elf` in one byte. The upload does not use the `.bin`. Repeat with `testing/hardware_logs/backup_mcu.sh` and `compare_base.py`.
