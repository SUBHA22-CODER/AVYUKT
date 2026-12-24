"""Turns sensor messages from the UNO Q microcontroller into the node's sensor file.

The microcontroller only copies register bytes. Everything that can be wrong is
checked here, where it can be tested without the board. The message is text:

    1;<uptime ms>;<BMP280>;<BH1750>
    1;93211;76:58:<24 calibration bytes>:<6 data bytes>;23:<2 data bytes>

"-" means that no chip answered. docs/MCU_INTEGRATION.md has the full format.
Standard library only, because this also runs in the Arduino app's container.
"""

import logging
import re
import struct

from .sensors import write_reading

log = logging.getLogger(__name__)

_BMP = re.compile(r"([0-9a-f]{2}):([0-9a-f]{2}):(?:(wait|other)|([0-9a-f]{48}):([0-9a-f]{12}))")
_LIGHT = re.compile(r"(23|5c):([0-9a-f]{4})")
_BMP280_ID = "58"
_NOT_MEASURED = 0x80000  # what the data registers hold until the first measurement


class BadMessage(ValueError):
    pass


def compensate(calibration: bytes, adc_t: int, adc_p: int) -> tuple[float, float]:
    """Temperature in °C and pressure in hPa: the formula in datasheet section 3.11.3."""
    t1, t2, t3, p1, p2, p3, p4, p5, p6, p7, p8, p9 = struct.unpack("<HhhHhhhhhhhh", calibration)
    a = (adc_t / 16384 - t1 / 1024) * t2
    b = (adc_t / 131072 - t1 / 8192) ** 2 * t3
    fine = a + b
    v1 = fine / 2 - 64000
    v2 = v1 * v1 * p6 / 32768 + v1 * p5 * 2
    v2 = v2 / 4 + p4 * 65536
    v1 = (p3 * v1 * v1 / 524288 + p2 * v1) / 524288
    v1 = (1 + v1 / 32768) * p1
    pressure = (1048576 - adc_p - v2 / 4096) * 6250 / v1
    pressure += (p9 * pressure * pressure / 2147483648 + pressure * p8 / 32768 + p7) / 16
    return round(fine / 5120, 2), round(pressure / 100, 2)


def _bmp280(field: str) -> dict:
    if field == "-":
        return {"problem": "no answer at 0x76 or 0x77"}
    match = _BMP.fullmatch(field)
    if not match:
        raise BadMessage("BMP280 field")
    address, chip, word, calibration, data = match.groups()
    if address not in ("76", "77"):
        return {"problem": f"0x{address} is not a BMP280 address"}
    if chip != _BMP280_ID:
        return {"problem": f"chip id is 0x{chip}, a BMP280 has 0x{_BMP280_ID}"}
    if word:
        return {"problem": "starting"}
    calibration, data = bytes.fromhex(calibration), bytes.fromhex(data)
    adc_p, adc_t = (int.from_bytes(part, "big") >> 4 for part in (data[:3], data[3:]))
    if len(set(calibration)) == 1 or len(set(data)) == 1:
        return {"problem": "bus fault"}
    if _NOT_MEASURED in (adc_p, adc_t):
        return {"problem": "no measurement yet"}
    try:
        temperature, pressure = compensate(calibration, adc_t, adc_p)
    except ZeroDivisionError:
        return {"problem": "bad calibration"}
    return {"temperature_c": temperature, "pressure_hpa": pressure}


def _bh1750(field: str) -> dict:
    if field == "-":
        return {"problem": "no answer at 0x23 or 0x5c"}
    match = _LIGHT.fullmatch(field)
    if not match:
        raise BadMessage("light field")
    # The scale ends at 54612.5 lx, so this value means "at least". Full sun is brighter.
    return {"illuminance_lx": round(int(match[2], 16) / 1.2, 1)}


def decode(message) -> tuple[int, dict, dict]:
    """Uptime in ms, then a reading or a "problem" for each sensor."""
    if not isinstance(message, str) or len(message) > 200:
        raise BadMessage("not a sensor message")
    parts = message.split(";")
    if parts[0] != "1":
        raise BadMessage("unknown message version")
    if len(parts) != 4 or not re.fullmatch(r"[0-9]{1,10}", parts[1]):
        raise BadMessage("wrong fields")
    return int(parts[1]), _bmp280(parts[2]), _bh1750(parts[3])


class SensorLink:
    """Asks the microcontroller and writes the file that the node reads.

    call() returns one message and may raise anything. When it fails the file is
    left alone, so the node sees the last reading grow old and then calls it stale.
    """

    def __init__(self, call, path):
        self._call = call
        self._path = path
        self._uptime = None
        self._light_seen = False
        self._said: dict[str, str] = {}

    def _say(self, what: str, state: str) -> None:
        """Log changes only."""
        if self._said.get(what) != state:
            self._said[what] = state
            log.log(logging.INFO if state == "OK" else logging.WARNING, "%s: %s", what, state)

    def poll(self, now) -> bool:
        """One round. Returns whether the file was written; never raises."""
        try:
            uptime, bmp, light = decode(self._call())
        except Exception as error:  # the Bridge raises many kinds
            self._say("microcontroller", f"no usable answer ({type(error).__name__})")
            return False
        self._say("microcontroller", "OK")
        # The counter also starts again by itself after 49.7 days.
        if self._uptime is not None and uptime < self._uptime:
            log.warning("microcontroller restarted")
        self._uptime = uptime
        self._say("BMP280", bmp.pop("problem", "OK"))
        self._say("BH1750", light.pop("problem", "OK"))
        self._light_seen |= bool(light)
        reading = {"sensor_id": "BMP280", "timestamp": now.isoformat(), **bmp}
        if self._light_seen:  # a sensor that was never found is not a fault
            reading["light"] = {"sensor_id": "BH1750", "timestamp": now.isoformat(), **light}
        try:
            write_reading(self._path, reading)
        except OSError as error:
            self._say("file", f"cannot be written ({type(error).__name__})")
            return False
        self._say("file", "OK")
        return True
