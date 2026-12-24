"""List what is measured, estimated, assumed and unknown about the motorcycle.

    python scripts/profile_report.py     # writes reports/motorcycle_profile.md
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "edge")]
from avyukt_edge.profile import STATUSES, ProfileError, load  # noqa: E402

# Shown to work on real hardware or not. Changed by hand, with the evidence.
COMPONENTS = ("BMP280 readings", "BH1750 readings", "Phone camera stream", "Phone GPS and heading",
              "Phone motion sensors", "UNO Q running the camera program", "Clock comparison",
              "Power while riding", "Vibration resistance", "Rain and dust protection")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", type=Path, default=ROOT / "config/motorcycle_profile.yaml")
    parser.add_argument("--output", type=Path, default=ROOT / "reports/motorcycle_profile.md")
    args = parser.parse_args(argv)
    try:
        profile = load(args.profile)
    except (OSError, ProfileError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    _, ready, missing = profile.camera()
    lines = ["# Motorcycle profile", "", "Made by `scripts/profile_report.py` from "
             "`config/motorcycle_profile.yaml`. Do not edit here.", "",
             "**Camera: ready.** All values it needs are measured." if ready else
             "**Camera: not ready.** Hazards stay unconfirmed until these are settled:"]
    lines += [f"- {m}" for m in missing]
    for status in (*STATUSES, "NOT_MEASURED"):
        chosen = [(k, e) for k, e in profile.entries.items() if e.status == status]
        lines += ["", f"## {status}: {len(chosen)}", ""]
        if status == "NOT_MEASURED":
            lines.append(", ".join(f"`{k}`" for k, _ in chosen) or "None.")
        elif chosen:
            lines += ["| Value | | Source |", "|---|---|---|"]
            lines += [f"| {k} | {e.value} | {e.source} |" for k, e in chosen]
        else:
            lines.append("None.")
    lines += ["", "## NOT_VERIFIED on hardware", "",
              "The evidence is in `docs/HARDWARE_VERIFICATION_REPORT.md`.", ""]
    lines += [f"- {c}" for c in COMPONENTS]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    known = sum(e.status != "NOT_MEASURED" for e in profile.entries.values())
    print(f"{known} of {len(profile.entries)} values known. Report: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
