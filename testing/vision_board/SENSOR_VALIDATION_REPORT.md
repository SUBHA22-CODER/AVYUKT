# Sensor validation

2026-12-24, 19:40 to 19:55 UTC, on the board, after the idle hour had passed.

| Item | Status | |
|---|---|---|
| BMP280 at `0x76` | VERIFIED | Raw message `76:58:…`, 58 is the BMP280's chip id |
| BH1750 at `0x23` | VERIFIED | Raw message `23:…` |
| 100 readings in a row | VERIFIED | 107 each in 9 minutes, 0 errors, longest gap 5.2 s |
| Restart of the sensor app only | VERIFIED | New reading 6 s later |
| Reaction to touch and light | NOT_VERIFIED | Needs the owner, see below |
| Accuracy | NOT_MEASURED | No reference instruments |
| **Sensors after a power loss** | **FAILED** | They stay silent until the app is started again |

| | Lowest | Highest | Different values |
|---|---|---|---|
| Temperature | 25.08 °C | 25.31 °C | 24 |
| Pressure | 1015.23 hPa | 1015.37 hPa | 15 |
| Light | 104.2 lx | 105.0 lx | 2, steady room light |

## What the reload wrote: nothing

Command: `arduino-app-cli app start --no-prepare --verbose ~/ArduinoApps/avyukt-sensors`

| Before | Result |
|---|---|
| Idle hour, firmware backup, sketch source, upload script | [All conditions met](../sensor_tests/2026-12-25-before-reload.txt) |
| Base firmware on the chip against Arduino's file | 0 of 265,460 bytes different |
| Chip against the backup of 17:08 | Changed only from `0x08100008` to `0x08114C67`, inside the sketch area: the sensor sketch loaded that evening |
| Sketch on the chip against the compiled one | **Identical, 85,096 bytes** |

The upload compares first and writes only what differs. Its [output](../sensor_tests/2026-12-25-reload.txt) has no "erased" or "wrote" line. It restarted the microcontroller and started the sketch. The first try was refused, because the app's Linux part was still running; that container was stopped first. The command also compiled the sketch again, with the same result. System packages are unchanged.

The chip was not read again afterwards.

## Finding: silent after a power loss

The sketch survives a power loss, but did not answer until the app was started again. The upload script sets a mark in the microcontroller's memory after loading, and such a mark is lost without power. That this mark is the cause is an assumption. On a motorcycle the sensors would be missing after every start. `arduino-app-cli` can start a default app with the board; this has not been set up or tried.

## Touch test, open

The recording on the board runs until 07:45 UTC on 2026-12-25 (13:15 IST), if the board stays on. An [earlier recording](../sensor_tests/bmp280/2026-12-24-light-changes.txt) shows light from 0 to 134 lx, but nobody confirmed why, and no clear warming.

[Readings](../sensor_tests/2026-12-25-readings.txt), [app restart and raw message](../sensor_tests/2026-12-25-app-restart.txt)
