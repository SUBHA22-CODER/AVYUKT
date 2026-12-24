"""Reads config/motorcycle_profile.yaml: what is known about the real installation.

Every value says whether it was measured. The file is ordinary YAML, but only two forms
of a line are accepted, so that no YAML package is needed on the board:

    name: NOT_MEASURED
    name: {value: 1.12, status: MEASURED, source: "tape measure, 2027-01-10"}
"""

import re
from dataclasses import dataclass
from pathlib import Path

STATUSES = ("MEASURED", "ESTIMATED", "ASSUMED")
TEXT, YES_NO, ORIENTATION = str, ("yes", "no"), ("landscape", "portrait")
# Text, a choice of words, or the smallest and largest believable number.
FIELDS = {
    "phone": {"model": TEXT, "length_mm": (90, 250), "width_mm": (45, 130),
              "thickness_mm": (4, 40), "weight_g": (80, 700)},
    "mount": {"type": TEXT, "position": TEXT, "vibration_damper": YES_NO,
              "vibration_rms_mps2": (0.0, 150.0), "weather_protection": TEXT},
    "camera": {"orientation": ORIENTATION, "height_m": (0.3, 3.0), "offset_m": (-0.6, 0.6),
               "to_reference_m": (-1.5, 1.5), "hfov_deg": (20.0, 140.0), "horizon": (0.1, 0.9),
               "pitch_deg": (-30.0, 45.0), "yaw_deg": (-15.0, 15.0), "roll_deg": (-45.0, 45.0),
               "nearest_road_m": (0.3, 30.0), "delay_s": (0.0, 10.0)},
    "uno_q": {"position": TEXT, "enclosure": TEXT, "cable_to_phone_m": (0.0, 5.0),
              "cable_to_power_m": (0.0, 5.0)},
    "sensors": {"bmp280_position": TEXT, "bh1750_position": TEXT, "i2c_cable_m": (0.0, 5.0)},
    "power": {"source": TEXT, "output_v": (3.0, 30.0), "output_a": (0.1, 20.0),
              "fuse_a": (0.1, 30.0), "lowest_v_while_starting": (0.0, 30.0)},
}
USED = ("height_m", "offset_m", "hfov_deg", "horizon", "yaw_deg")
MAX_ROLL_DEG = 2.0  # a tilted picture is not corrected; turn the mount instead
_FULL = re.compile(r'\{value: ("[^"]*"|[^,"{}]+), status: (\w+), source: "([^"]+)"\}')


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    value: object = None
    status: str = "NOT_MEASURED"
    source: str = ""


@dataclass(frozen=True)
class Profile:
    entries: dict  # "camera.height_m": Entry

    def camera(self) -> tuple[dict, bool, list[str]]:
        """(settings for the node, whether all are measured and usable, what is missing)."""
        settings, missing = {}, []
        for name in (*USED, "roll_deg", "orientation"):
            entry = self.entries[f"camera.{name}"]
            if entry.status != "MEASURED":
                missing.append(f"camera.{name}: {entry.status}")
            if name in USED and entry.value is not None:
                settings[name] = entry.value
        roll = self.entries["camera.roll_deg"].value
        if roll is not None and abs(roll) > MAX_ROLL_DEG:
            missing.append(f"camera.roll_deg: turn the mount until roll is below {MAX_ROLL_DEG}")
        if self.entries["camera.orientation"].value == "portrait":
            missing.append("camera.orientation: landscape is needed")
        return settings, not missing, missing


def _value(text, rule, where):
    text = text.strip().strip('"')
    if rule is TEXT:
        return text
    if isinstance(rule[0], str):
        if text not in rule:
            raise ProfileError(f"{where}: must be {' or '.join(rule)}")
        return text
    try:
        number = float(text)
    except ValueError:
        raise ProfileError(f"{where}: not a number") from None
    if not rule[0] <= number <= rule[1]:
        raise ProfileError(f"{where}: must be between {rule[0]} and {rule[1]}")
    return number


def load(path) -> Profile:
    """Raises ProfileError with the line, or OSError."""
    entries, section = {}, None
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = re.sub(r'^((?:[^"#]|"[^"]*")*)#.*', r"\1", line).rstrip()
        if not line:
            continue
        where = f"line {number}"
        if match := re.fullmatch(r"(\w+):", line):
            section = match[1]
            if section not in FIELDS:
                raise ProfileError(f"{where}: unknown part {section}")
            continue
        match = re.fullmatch(r"  (\w+): (.+)", line)
        if not match or section is None or match[1] not in FIELDS[section]:
            raise ProfileError(f"{where}: not understood")
        key, text = f"{section}.{match[1]}", match[2].strip()
        if key in entries:
            raise ProfileError(f"{where}: {key} is there twice")
        if text == "NOT_MEASURED":
            entries[key] = Entry()
            continue
        full = _FULL.fullmatch(text)
        if not full or full[2] not in STATUSES:
            raise ProfileError(f"{where}: needs value, status ({', '.join(STATUSES)}) and source")
        entries[key] = Entry(_value(full[1], FIELDS[section][match[1]], where), full[2], full[3])
    expected = {f"{part}.{name}" for part, names in FIELDS.items() for name in names}
    if missing := expected - entries.keys():
        raise ProfileError(f"missing: {', '.join(sorted(missing))}")
    return Profile(entries)
