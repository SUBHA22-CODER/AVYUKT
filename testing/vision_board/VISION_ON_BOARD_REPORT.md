# Can the UNO Q run AVYUKT's vision?

**Status: PARTIALLY_VERIFIED** (2026-12-24). It runs and finds almost the same as the laptop, but **too slowly for the planned 5 pictures a second**. A ten-minute run was not completed: the board lost power after about 5 minutes ([audit](#power-and-reliability-audit)). **No load tests until the conditions there are met.** No live camera was used.

**Update 2026-12-25:** a new charger passed [one idle hour](POWER_VALIDATION_REPORT.md), and the [sensors](SENSOR_VALIDATION_REPORT.md) answer again. Load tests stay locked: the cable's rating is unknown, and the owner has to agree and be there. The staged test (`stage_test.py`, 2, 5 and 10 minutes, with the complete camera program) is ready and was tried on the laptop only. Real phone: [not connected yet](LIVE_CAMERA_VALIDATION_REPORT.md).

## Installation

| | |
|---|---|
| Board | ARM64, 4 cores at 2.0 GHz, 3.7 GB RAM, Debian 13, glibc 2.41, Python 3.13.5 |
| Packages | numpy 2.4.6, opencv-python-headless 5.1.0.95, onnxruntime 1.32.0, the same as on the laptop. ONNX Runtime brought flatbuffers 26.12.11, packaging 26.4, protobuf 7.37.1 |
| Place | `~/avyukt-vision/venv`, 224 MB. No system change: package list identical before and after |
| How | Files downloaded on the laptop and checked by [checksum](wheels.sha256), then [install.sh](install.sh). [Log](2026-12-24-install.txt) |
| Import tests | All three passed |
| Firmware backup | Checksum still correct |

**Added later the same day: psutil 7.2.2**, the laptop's version, which the camera **node program** needs. Only this package was added, without network or dependencies: [install_psutil.sh](install_psutil.sh), [checksum](psutil.sha256), [log](2026-12-24-psutil.txt). The interpreter belongs to the separate environment, the other packages and the system are unchanged. Its processor and memory values were compared with the kernel's for 5 s, without load, see the end of the log.

The measurements below were made before that, with the vision part alone. **The complete node program has not run on the board.**

## Speed, with the real night video (478×850)

| Variant | Detector, median | Whole pipeline, median | P95 | Memory |
|---|---|---|---|---|
| **OpenCV** | 165 ms | **225 ms** | 254 ms | 108 MB |
| ONNX Runtime, 4 threads | 178 ms | 241 ms | 275 ms | 141 MB |
| ONNX Runtime, 2 threads | 261 ms | 320 ms | 350 ms | 139 MB |

| Real time, single JPEG pictures | Reached | Behind at the end |
|---|---|---|
| 5 a second | 3.8 a second | 13 s |
| 4 a second | 3.8 a second | 3.8 s |

The processor used about 2.8 of 4 cores. The hottest sensor rose from 43 to 57 °C over the short runs, without slowing down. **Whether the heat settles is unknown**, because the long run failed.

**What slowness costs, simulated:** stopped vehicles reported in 34 of 36 rides at 5 pictures a second, 31 at 4, **19 at 3**, 8 at 2. No false reports ([log](2026-12-24-picture-rate.txt)).

## Same results as the laptop?

Same video, 190 pictures: 175 detections found by both, 10 only by the laptop, 6 only by the board, all of these with scores below 0.48. Score difference: median 0.013. The cause was not examined. This compares two machines and says nothing about accuracy.

## Power and reliability audit

2026-12-24, 18:09 to 18:25 UTC (23:39 to 23:55 IST). Read only: no load, no restart, no change to the board's system.

**Diagnosis: the board completely lost power for about 1½ to 2 minutes. Why is not known.**

| Statement | Confidence | Evidence |
|---|---|---|
| All power was lost, it was not just a restart | High | The clock chip began again at zero. A restart with power present keeps it running, as at 12:38 UTC |
| Power was away for more than a moment | High | Last reading saved 17:49:33. Power back about 17:51:31: kernel start 17:51:43, clock chip then at 12 s. Arduino says the board starts by itself when power is supplied, so a short dip would have ended sooner |
| Not a kernel crash or watchdog alone | High | Neither cuts the power. The watchdog is inactive |
| Not overheating | Fairly high | Hottest reading before it was 57 °C; the kernel slows down at 90 °C and stops at 110 °C. The temperature in the last minutes was not saved |
| Undervoltage or a weak supply | **Unknown** | The board has no readable voltage. A supply that switched itself off for two minutes would look the same |
| Plug, cable, switch or socket | **Unknown** | Would look the same. The laptop logged no mains change then, but it may be on another socket |

**Load:** the run used less than full load. Three short full-load runs before it and two after it caused no loss. That does not clear the supply.

**The log has a hole.** The system saves its log only every 5 minutes. Its last line is from 17:44:44, five minutes before the loss, so missing error messages prove nothing about those minutes. Only messages of the highest levels are saved at once, and there are none.

### Every earlier start

None of the 7 earlier sessions ended with a proper shutdown. In 5 of the 6 earlier restarts that could be checked, the clock chip also began at zero, so power had been removed. Sudden power loss can damage stored files; the file system repaired itself each time.

**One was different: 12:38 UTC (18:08 IST).** The clock chip kept running, so power stayed on, and the board restarted within 37 s. Holding the power button for 5 s does exactly this, according to Arduino. A crash cannot be ruled out. No command of this project ran then.

### What the board can and cannot show

| | |
|---|---|
| Chip temperature | Yes, 10 sensors inside the main chip. The BMP280 measures the air at the sensor, not the chip |
| Processor clock, load, memory, running time | Yes |
| Voltage, current, undervoltage warning | **NOT MEASURED.** No such interface: the kernel's power supply list is empty and there is no voltage sensor |
| What the charger offers | **NOT MEASURED.** The USB-C port says `default` and power delivery `0.0`. Whether the driver fills these in was not established |
| USB disconnects | No message. No computer is on the USB port |
| Crash records | None found; one folder is not readable without administrator rights |

**To measure outside:** an inline USB-C meter that supports 5 V and 3 A, between charger and board. Read the lowest voltage and highest current during a test.

### Idle baseline

60 samples in 10 minutes, 18:12 to 18:22 UTC, with only the sensor program running:

| | Lowest | Median | Highest |
|---|---|---|---|
| Hottest chip sensor | 35.7 °C | 36.3 °C | 37.9 °C |
| Processor use, all cores | 0.5 % | 0.7 % | 24 %, one short peak |
| Clock | 1305 MHz | 1305 MHz | 1420 MHz |
| Memory available | 3037 MB | 3055 MB | 3059 MB |

The temperature was steady. There was no restart: the board had been running for 30 minutes at the last check. Ten idle minutes say nothing about the supply under load.

### Arduino's requirements

From the [datasheet](https://docs.arduino.cc/resources/datasheets/ABX00162-ABX00173-datasheet.pdf), version of 23 December 2026:

- "Use a supply and cable rated for 5 V at 3 A to avoid undervoltage during short activity peaks".
- USB-C input 4.5 to 5.5 V. "Brief dips can cause resets or link drops."
- Air near the board: -10 to 60 °C. This is not the chip temperature.

### For the owner to check

Unplug the charger from the wall before touching the cable or connector.

- [ ] What happened at about 23:19 IST: was a plug, cable, switch or the board touched? Did the power fail?
- [ ] At about 18:08 IST: was the board's button held?
- [ ] Charger label, "Output": is there a line with **5 V and 3 A**? A high watt number alone is not enough
- [ ] Cable: rated for 3 A, short, undamaged, not loose at either end
- [ ] Connector on the board: clean, straight, plug sits firmly
- [ ] Charger directly in a wall socket: no power bank, hub, laptop port or loose extension
- [ ] Nothing else on the same charger
- [ ] Board on a hard surface that does not conduct, with air around it

### When the ten-minute test may run again

All of these must be true:

1. The label shows 5 V and 3 A, the cable is rated for 3 A, and the list above is done.
2. The 23:19 loss is explained, or the charger and cable have been replaced.
3. One hour idle on that supply without a restart.
4. Hottest chip sensor below 45 °C before the start.
5. The test writes temperature, clock and running time to storage **every second**, so that nothing is lost again.
6. The owner agrees and stays with the board.

Then in steps of 2, 5 and 10 minutes, with a pause until the chip is below 45 °C. **Stop at once** at 70 °C, at a clock below 1.9 GHz under load, at any kernel power or heat message, or at any restart. The limits of 45 °C, 70 °C and 1.9 GHz are this project's own cautious choice, not Arduino's.

If power is lost again on a good supply, no more tests without a meter.

**Switch off properly before unplugging:** `ssh -t -i KEY arduino@BOARD sudo poweroff`, then wait until the lights settle.

Evidence: [collected data](../hardware_logs/2026-12-24-power-audit.txt), [gaps between starts](../hardware_logs/2026-12-24-power-gaps.txt), [idle baseline](../hardware_logs/2026-12-24-idle-baseline.txt). Scripts: `power_audit.sh`, `power_gaps.sh`, `idle_baseline.sh` in `testing/hardware_logs/`.

Two short runs (91 s together) had already been made before the restart was noticed.

## Repeat

`measure.sh` and `realtime.sh` on the board, `compare.py` and `picture_rate.py` on the laptop.
