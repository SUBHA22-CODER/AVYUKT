# AVYUKT — Hardware Architecture, Wiring & Proposed BOM

> **Status: Design-Phase / Proposed Hardware Reference**
> No custom PCB, finalized enclosure, field power pack, or production Bill of Materials (BOM) exists in this repository yet. Board specifications, headers, voltage domains, and pin warnings below are verified against official **Arduino UNO Q (`SKU: ABX00162`)** documentation (`docs.arduino.cc/hardware/uno-q/` and `ABX00162-datasheet.pdf`). All external camera, sensor, modem, and DC supply choices are **PROPOSED / TBD** and **have not been bench-tested together**.

---

## 1. Hardware Block Diagram

![AVYUKT Hardware Block Diagram](./images/hardware-block.png)

*Editable source:* [`docs/diagrams/hardware-block.mmd`](./diagrams/hardware-block.mmd)

---

## 2. Reference Board — Arduino UNO Q (`SKU: ABX00162`)

The Arduino UNO Q uses a **dual-brain architecture** combining a Debian Linux application processor (MPU) with a real-time microcontroller (MCU), bridged internally via Arduino **Bridge RPC**:

| Subsystem | Verified Official Specification (`ABX00162`) | Role in AVYUKT (Proposed) |
| :--- | :--- | :--- |
| **Microprocessor (MPU)** | Qualcomm® Dragonwing™ QRB2210 — Quad-core Arm® Cortex®-A53 @ 2.0 GHz | Video capture, frame validation, visibility & obstruction CV, event building, TLS upload |
| **GPU / ISP** | Adreno™ 702 GPU @ 845 MHz; dual ISPs (up to 25 MP @ 30 fps) | Edge CV / vision acceleration (utilization & benchmarks TBD) |
| **Microcontroller (MCU)** | STMicroelectronics STM32U585 — 32-bit Arm® Cortex®-M33 @ 160 MHz (2 MB Flash, 786 KB SRAM) | Watchdog/health monitor, onboard LED indicators, optional real-time 3.3 V sensors |
| **Memory & Storage** | 2 GB LPDDR4 + 16 GB eMMC **or** 4 GB LPDDR4 + 32 GB eMMC (variant TBD) | Linux OS, container/service runtime, bounded offline event retry queue |
| **Operating Systems** | MPU: upstream Debian Linux (Docker/Compose supported); MCU: Zephyr OS / Arduino sketches | Separate compute-heavy vision from real-time health monitoring |
| **Wireless** | Onboard dual-band Wi-Fi® 5 (2.4/5 GHz) + Bluetooth® 5.1 (`WCBN3536A`) | Development/bench uplink or gateway-backed roadside uplink |
| **USB-C® Port** | USB Host/Device role switching, 5 V / 3 A PD input contract, DisplayPort video out (via dongle) | Primary proposed camera bus (USB UVC via hub) or bench power |
| **Onboard Indicators** | 4× RGB LEDs, 8×13 blue LED matrix, 1× user push-button | Local status/fault diagnostics (camera fault, offline queue, active hazard) |

---

## 3. Voltage Domains & Power Architecture

| Power Rail | Voltage | Source / Regulation | Notes & Safety Limits |
| :--- | :--- | :--- | :--- |
| **`VIN`** | **7 V – 24 V DC** | External DC supply (TBD) | Feeds onboard buck converter → Schottky Diode-OR onto `5V_SYS`. Use inline fuse and polarity/TVS protection in field deployments. |
| **`USB-C VBUS`** | **5 V DC (up to 3 A)** | USB-C PD contract | Board requests 5 V / 3 A max only — it does **not** negotiate 9 V / 12 V / 20 V PD profiles. |
| **`+5V_SYS`** | **5.0 V (up to 3 A)** | `USB-C VBUS` or `VIN` buck output | System rail feeding PMIC and exposed on `JANALOG`, `JSPI`, and `JMISC`. |
| **`+3V3`** | **3.3 V** | PMIC / onboard regulator | Powers STM32U585 MCU, `QWIIC1`, `JDIGITAL`, `JANALOG`, and 3.3 V portion of `JMISC`. |
| **`+1V8`** | **1.8 V** | PMIC LDO from `5V_SYS` | Powers Qualcomm QRB2210 I/O banks, `JCTL`, `JMEDIA`, and 1.8 V portion of `JMISC`. |

> **Power brownout guidance:** If attaching both a USB UVC camera and a USB 4G/LTE cellular modem to the single USB-C port, use a **powered USB-C hub** with adequate external 5 V current margin rather than pulling peripheral peak current solely through the board. Actual AVYUKT power draw has **not yet been measured**.

---

## 4. Detailed Circuit / Wiring Schematic (Proposed)

![AVYUKT Proposed Hardware and Wiring Schematic](./images/circuit-wiring.png)

*Editable vector schematic:* [`docs/diagrams/circuit-wiring.svg`](./diagrams/circuit-wiring.svg)

### Why the Camera Is NOT Wired to GPIO
- A **USB UVC camera** transmits high-speed differential USB video frames over the **USB-C® Host bus** directly to the Debian Linux `V4L2` subsystem on the QRB2210 MPU — **not** to Arduino digital/analog GPIO pins.
- A **MIPI-CSI camera** (alternative option) requires high-speed 1.8 V differential CSI lanes routed on the bottom **`JMEDIA`** header through an appropriate adapter board (such as the Arduino UNO Media Carrier) — **not** GPIO pins.
- Similarly, the STM32U585 exposes an 8-bit parallel `PSSI` bus on `JMISC` (3.3 V domain), which is **not used** in the baseline AVYUKT proposal.

---

## 5. Connector & Pin-Mapping Table

Every pin assignment below is either verified from official `ABX00162` documentation or explicitly marked **Proposed / TBD**. No pin numbers are guessed for unfinalized bottom-header breakouts.

| Connector / Header | Physical / Logic Domain | Pin / Signal | Direction / Role | AVYUKT Status |
| :--- | :--- | :--- | :--- | :--- |
| **`USB-C®`** | USB-C (5 V / 3 A PD + USB Host/Dev) | `VBUS` (5 V), `GND`, USB differential data | Camera option 1 (USB UVC via hub) &/or bench power | **Proposed (Preferred)** |
| **`VIN` / Power** | 7 V – 24 V DC input | `VIN` + `GND` | Field DC input → onboard buck → `5V_SYS` | **Proposed (TBD supply)** |
| **`QWIIC1`** | 4-pin, **3.3 V** (`I2C4`) | Pin 1: `GND`<br>Pin 2: `3.3V`<br>Pin 3: `I2C4_SDA` (`PD13`)<br>Pin 4: `I2C4_SCL` (`PD12`) | Optional environmental / visibility / RTC sensor | **Optional / TBD** (not in final BOM) |
| **`JDIGITAL`** | 18-pin, **3.3 V** MCU logic | `D0`: `RX` (`PB7`, USART1)<br>`D1`: `TX` (`PB6`, USART1)<br>`D3`: PWM *(NOT 5 V-tolerant!)*<br>`D10–D13`: SPI (`SS/MOSI/MISO/SCK`)<br>`D20/D21`: `SDA/SCL` | Optional 3.3 V UART GNSS or modem (level-shift if 1.8 V / 5 V) | **Optional / TBD** |
| **`JANALOG`** | 14-pin, **3.3 V** MCU logic | `A0` (`PA4`), `A1` (`PA5`) *(NOT 5 V-tolerant!)*<br>`A2–A5`: ADC<br>`BOOT` (`PH3`), `RST`, `3.3V`, `5V`, `GND`, `AREF` | Power taps (`5V`/`GND`) or future analog diagnostics | **Unused / Reserved** |
| **`JSPI`** | 6-pin (2×3), **3.3 V** (`SPI2`) | Pin 1: `MISO` (`PC2`)<br>Pin 2: `5V_SYS`<br>Pin 3: `SCK` (`PD1`)<br>Pin 4: `MOSI` (`PC3`)<br>Pin 5: `MCU_RST`<br>Pin 6: `GND` | Shares `SPI2` peripheral with `JDIGITAL` SPI — cannot run independently | **Unused / Reserved** |
| **`JMEDIA`** | High-speed bottom header, **1.8 V** MPU | MIPI-CSI / MIPI-DSI lanes *(exact pin numbers per `ABX00162` datasheet)* | Camera option 2 (requires Media Carrier / adapter) | **Alternative / Unfinalized** |
| **`JMISC`** | 60-pin bottom header (1.27 mm), **mixed 1.8 V MPU / 3.3 V MCU** | MCU `PSSI`, `SDMMC1`, `TRACE`, `I2C4`, MPU `SE0` (1.8 V), audio, `+5V_SYS`/`+3V3`/`+1V8` *(per datasheet)* | Advanced expansion only; not used in baseline design | **Unused / Reserved** |
| **`JCTL`** | 10-pin (2×5), **1.8 V ONLY** MPU | Pin 1: `GND`<br>Pin 2: `SE4_UART_TX` (MPU console) | Bring-up / Linux serial debug console **with 1.8 V cable only** | **Debug Only** |

### Critical Pin-Safety Warnings
1. **`JCTL` is strictly 1.8 V logic.** Connecting a standard 3.3 V or 5 V USB-to-TTL serial adapter directly to `JCTL` can permanently damage the Qualcomm QRB2210 SoC.
2. **`JDIGITAL` pin `D3` is NOT 5 V-tolerant** (max ~3.6 V).
3. **`JANALOG` pins `A0` (`PA4`) and `A1` (`PA5`) are NOT 5 V-tolerant.**
4. **`JMISC` mixes 1.8 V MPU and 3.3 V MCU pins.** Verify exact rail/domain on the `ABX00162` datasheet before attaching any jumper or daughterboard.
5. **`JSPI` shares `SPI2` with `JDIGITAL`.** Do not assign both headers to independent SPI devices.

---

## 6. Proposed Bill of Materials (BOM)

> **No final BOM or pricing is committed.** Items marked `TBD` have not been selected, purchased, or verified against thermal/power budgets.

| Item | Component | Qty | Interface | Selection Status |
| :--- | :--- | :---: | :--- | :--- |
| 1 | Arduino UNO Q (`ABX00162`, 2/16 GB or 4/32 GB) | 1 | Core compute board | **Selected (reference platform)** |
| 2 | Camera module (USB UVC camera *or* MIPI-CSI + Media Carrier) | 1 | USB-C Host *or* `JMEDIA` | **TBD (unfinalized)** |
| 3 | Powered USB-C hub (PD pass-through + external 5 V input) | 1 | USB-C Host | **Proposed (if using USB camera/modem)** |
| 4 | Power supply (bench 5 V/3 A USB-C PD *or* field 7–24 V DC regulated + fuse/TVS) | 1 | USB-C or `VIN` | **TBD (depends on deployment site)** |
| 5 | Network backhaul (onboard Wi-Fi 5 *or* external USB 4G/LTE modem + SIM) | 1 | Onboard / USB Host | **TBD** |
| 6 | Optional environmental / visibility / RTC sensor | 0–1 | `QWIIC1` (3.3 V `I2C4`) | **Optional / TBD** |
| 7 | Optional GNSS receiver (if node location is not statically surveyed) | 0–1 | USB Host or `JDIGITAL` 3.3 V UART | **Optional / TBD** |
| 8 | Weatherproof roadside enclosure, optical window, sunhood, desiccant, mounting bracket | 1 | Mechanical / thermal | **TBD (required before outdoor trials)** |
| 9 | Inline fuse holder, TVS/polarity protection, UV-rated cabling & cable glands | 1 set | Power & ingress safety | **TBD (required before field wiring)** |

---

## 7. Roadside Deployment & Environmental Considerations (India)

Before moving any prototype outdoors, the enclosure and power design must account for:
- **Thermal headroom:** Ambient highway temperatures in parts of India exceed 45 °C; inside a sealed sun-exposed box temperatures rise higher. Passive/shaded thermal management or derating must be measured.
- **Monsoon & ingress:** Sealed enclosure (target IP rating TBD, typically IP65+ for roadside electronics), drip loops, breathable pressure-equalizing vent, and optical window coating/hood to reduce rain streaking.
- **Winter fog & condensation:** Sealed anti-fog window or gentle desiccant/thermal strategy to prevent internal condensation inside the enclosure.
- **Direct glare & night headlights:** Proper camera mounting height, tilt angle, and sunhood to limit blooming from sunrise/sunset and high-beam oncoming traffic.
- **Power transients:** Automotive/solar/grid DC lines require fusing, reverse-polarity protection, and transient suppression upstream of `VIN`.

---

## 8. Bench Bring-Up & Verification Checklist (NOT YET EXECUTED)

> **NOT VERIFIED:** None of the steps below have been run because hardware integration code and a finalized BOM are not yet in this repository.

- [ ] Confirm board SKU (`ABX00162`) and RAM/eMMC variant (2/16 GB vs 4/32 GB).
- [ ] Verify power rails with a multimeter before attaching any peripherals (`USB-C` 5 V/3 A PD or fused `VIN` 7–24 V DC).
- [ ] Confirm Debian Linux boots on QRB2210 and Zephyr/Arduino sketch responds via `Bridge RPC`.
- [ ] Confirm camera enumeration (`/dev/video*` for USB UVC, or carrier-verified CSI pipeline).
- [ ] Measure continuous idle vs CV-load current draw and SoC temperature over multi-hour soak test.
- [ ] Validate `JCTL` debug console strictly with a **1.8 V** UART adapter (if serial debug is needed).
- [ ] Verify network reconnect and offline ring-buffer behavior under forced link loss.
- [ ] Document actual tested pinout, camera model, power draw, and thermal measurements back into this file.

---

## 9. Official References

- Arduino UNO Q Documentation Hub: https://docs.arduino.cc/hardware/uno-q/
- Arduino UNO Q Datasheet (`ABX00162`): https://docs.arduino.cc/resources/datasheets/ABX00162-datasheet.pdf
- Arduino UNO Q User Manual: https://docs.arduino.cc/tutorials/uno-q/user-manual/
