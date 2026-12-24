# Calibration of sensors, position, clocks and links

> **Nothing here has been carried out.** Write results into [HARDWARE_VERIFICATION_REPORT.md](./HARDWARE_VERIFICATION_REPORT.md) with date and raw values.

| What | Procedure | Accept if |
|---|---|---|
| **BMP280 temperature** | Beside a thermometer in still air, 15 minutes, `check_sensors --seconds 60` | Within 2 °C. Heat from the UNO Q or engine gives higher values: mount it away from both |
| **BMP280 pressure** | Compare with a weather station's *station* pressure, or carry it up 10 m | Within 3 hPa, or about 1.2 hPa less at 10 m higher |
| **BH1750** | Covered, indoors, in daylight. If possible beside a light meter | Near 0, then rising in this order. It has no identity register |
| **GPS position** | Standing still under open sky for 5 minutes | Spread fits the reported accuracy |
| **GPS speed** | Steady speed on closed ground, compared with a second GPS | Within 1 km/h. A speedometer often shows too much |
| **GPS heading** | Straight road of known direction, both ways, above 20 km/h | Within 5° |
| **Accelerometer** | Phone still, each of the 6 sides down | 9.8 ± 0.3 m/s² in total |
| **Gyroscope** | Still for 1 minute, then one exact full turn | Below 0.01 rad/s, then 360 ± 5° |
| **Orientation** | Phone in the mount, bike upright, then on the side stand | Roll near 0, then the stand's angle by spirit level |
| **Vibration** | Record the accelerometer: engine off, idling, riding | Value for `vibration_rms_mps2`. Compare sharpness in the footage report |
| **Microcontroller link** | Sensor app for 10 minutes, restarted once | Readings return without help |
| **Clocks** | `date -u` on the UNO Q beside a UTC clock on the phone | Within 0.5 s |
| **Power** | See [POWER_AND_THERMAL_REQUIREMENTS.md](./POWER_AND_THERMAL_REQUIREMENTS.md) | |

## What the values are used for

- **BMP280 and BH1750:** information on the dashboard. They never decide about fog or a hazard.
- **GPS speed:** without it no stopped vehicle is recognised.
- **Orientation:** recognises leaning, in recordings only. The live path has no app yet that sends it.
- **Accelerometer:** vibration only. In a steady curve it shows no lean, because gravity and the sideways force add up along the bike's own axis.
- **Gyroscope:** stored, not used.

Sensor pins are in [HARDWARE.md](./HARDWARE.md). They come from Arduino's documentation, and the I²C scan has to confirm them.
