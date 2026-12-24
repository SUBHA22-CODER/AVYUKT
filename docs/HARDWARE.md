# AVYUKT — Hardware Reference, Pin Safety & BMP280 Contract

> **Status: see [HARDWARE_VERIFICATION_REPORT.md](./HARDWARE_VERIFICATION_REPORT.md). Only an LED test has run on the board; the sensors are wired according to the owner, not verified.** Board facts are referenced from official **Arduino UNO Q (`SKU: ABX00162`)** documentation (`docs.arduino.cc/hardware/uno-q/`, `ABX00162-datasheet.pdf`, and the UNO Q user manual). Check official docs again before wiring.

---

## 1. Hardware Block Diagram

![AVYUKT Hardware Block Diagram](./images/hardware-block.png)

*Editable source:* [`docs/diagrams/hardware-block.mmd`](./diagrams/hardware-block.mmd)

---

## 2. Reference Board — Arduino UNO Q (`SKU: ABX00162`)

| Subsystem | Official Specification | Role in AVYUKT |
|---|---|---|
| **MPU** | Qualcomm® Dragonwing™ QRB2210 — Quad-core Arm® Cortex®-A53 @ 2.0 GHz | Debian Linux; runs `avyukt_edge` Python pipeline |
| **GPU / ISP** | Adreno™ 702 GPU @ 845 MHz; dual ISPs (up to 25 MP @ 30 fps) | Not currently used (pipeline runs OpenCV DNN on CPU) |
| **MCU** | STMicroelectronics STM32U585 — Cortex®-M33 @ 160 MHz (2 MB Flash, 786 KB SRAM) | Owns I²C headers/Qwiic; future BMP280 reader & watchdog |
| **RAM / Storage** | 2 GB LPDDR4 + 16 GB eMMC **or** 4 GB LPDDR4 + 32 GB eMMC | OS + Python dependencies + runtime |
| **OS / IPC** | Debian Linux (MPU) · Zephyr OS / Arduino sketches (MCU) · `Bridge` RPC | Linux calls MCU via `Bridge.call` / `Bridge.provide` |
| **Wireless** | Dual-band Wi-Fi® 5 + Bluetooth® 5.1 (`WCBN3536A`) | Local uplink (or external USB 4G/LTE modem, TBD) |
| **Power Inputs** | USB-C® 5 V / 3 A PD max (does **not** negotiate 9/12/20 V) or `VIN` 7–24 V DC | Use external fuse + polarity/TVS protection in the field |
| **I²C Buses** | `D20` = SDA, `D21` = SCL (`Wire`); Qwiic connector (`Wire1`, **3.3 V only**) | Controlled by the MCU |

---

## 3. Proposed Wiring Schematic

![AVYUKT Proposed Hardware and Wiring Schematic](./images/circuit-wiring.png)

*Editable vector schematic:* [`docs/diagrams/circuit-wiring.svg`](./diagrams/circuit-wiring.svg)

- **USB UVC camera (preferred option, TBD):** Connects via a **powered USB-C hub** to the Linux MPU (`V4L2`, `/dev/video*`), **not** to GPIO pins.
- **MIPI-CSI camera (alternative, unfinalized):** Uses bottom header `JMEDIA` (1.8 V MPU domain) via a compatible carrier/adapter.

### Critical Pin-Safety Warnings
1. **`JCTL` is strictly 1.8 V logic.** Never attach a 3.3 V or 5 V USB-to-TTL adapter directly.
2. **`JDIGITAL` pin `D3` and `JANALOG` pins `A0`/`A1` are NOT 5 V-tolerant.**
3. **Qwiic connector (`Wire1`) is 3.3 V only.** Check sensor breakout voltage and logic levels before connecting.
4. **`JMISC` mixes 1.8 V MPU and 3.3 V MCU rails.** Verify exact pin definitions in the `ABX00162` datasheet.
5. **`JSPI` shares `SPI2` with `JDIGITAL`.**

---

## 4. BMP280 Sensor Integration (Optional Context Only)

Both I²C buses belong to the STM32U585 microcontroller, so Python on Linux cannot read a BMP280 directly. The implemented edge software (`edge/avyukt_edge/sensors.py`) therefore reads a small JSON file named by `sensor_file` in `config/node.json`:

```json
{"sensor_id": "BMP280-01", "temperature_c": 27.4, "pressure_hpa": 1007.8, "timestamp": "2026-12-22T12:00:00+00:00"}
```

- **Implemented:** `SensorFile` parses the file, checks staleness (`max_age_s = 120 s`), checks BMP280 datasheet bounds (`-40..85 °C`, `300..1100 hPa`), reports `OK`/`STALE`/`IMPLAUSIBLE`/`UNAVAILABLE` in heartbeats, and never crashes or blocks camera processing.
- **Written, not hardware-tested:** the microcontroller sketch for BMP280 and BH1750 and the Python `Bridge` writer, see [MCU_INTEGRATION.md](./MCU_INTEGRATION.md).
- **BH1750 (light, optional):** read from an optional `light` part of the same file, only once a sensor has been found.
- **Important:** The BMP280 measures temperature and pressure only — **not humidity or visibility** — and AVYUKT **never** uses it to decide on a hazard.

---

## 5. Proposed Bill of Materials (BOM — Unfinalized)

| Item | Component | Status |
|---|---|---|
| 1 | Arduino UNO Q (`ABX00162`, 2/16 GB or 4/32 GB) | Selected (reference platform) |
| 2 | Camera (USB UVC *or* MIPI-CSI + Media Carrier, or phone IP camera for initial bench) | TBD |
| 3 | Powered USB-C hub (external 5 V supply) | Proposed (if USB camera/modem) |
| 4 | Power supply (5 V/3 A USB-C PD bench, or fused 7–24 V DC field) | TBD |
| 5 | Network backhaul (onboard Wi-Fi 5 or USB 4G/LTE modem + SIM) | TBD |
| 6 | Optional BMP280 breakout (3.3 V Qwiic / I²C) | Optional / TBD |
| 7 | Weatherproof enclosure (IP65+), sunhood, optical window, desiccant, UV cabling | TBD (required before outdoor use) |

---

## 6. First Steps on Physical UNO Q Hardware (NOT YET EXECUTED)

1. Install packages from `edge/requirements.txt` using the board's own Python 3.11+ environment.
2. Copy `models/yolox_nano.onnx` and `clips/demo.avi` (or a recorded clip) to the board.
3. Run the edge node on the clip and inspect `processing_ms_median` and `processing_ms_p95` in heartbeats/console. Because frames are sampled at `5 fps`, P95 must stay well below `200 ms`.
4. Monitor memory, CPU, and SoC temperature for at least 30 minutes.
5. Only then connect a live camera stream.

Keep all equipment indoors or on a private site. Installing anything near a public road requires authorization, a weatherproof enclosure, and secure mounting.
