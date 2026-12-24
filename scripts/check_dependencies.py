"""Look up the installed packages in the public OSV database of known faults.

    python scripts/check_dependencies.py

Sends only package names and versions to api.osv.dev. Nothing is installed or
changed. Exit code 1 means that a package AVYUKT uses has a known fault, and 2
that the check could not be made. pip and setuptools only install packages, so
they are listed but do not fail the check.
"""

import json
import sys
import urllib.request
from importlib.metadata import distributions

URL = "https://api.osv.dev/v1/querybatch"
INSTALLERS = {"pip", "setuptools", "wheel"}
KNOWN_FAULTY = ("jinja2", "2.4.1")  # proves that the lookup works


def ask(packages) -> list[list[str]]:
    body = {"queries": [{"package": {"name": name, "ecosystem": "PyPI"}, "version": version}
                        for name, version in packages]}
    request = urllib.request.Request(
        URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        results = json.load(answer)["results"]
    if len(results) != len(packages):
        raise ValueError("incomplete answer")
    return [[fault["id"] for fault in result.get("vulns", [])] for result in results]


def main(ask=ask) -> int:
    packages = sorted({(d.metadata["Name"].lower(), d.version) for d in distributions()})
    try:
        *found, control = ask([*packages, KNOWN_FAULTY])
    except (OSError, ValueError, KeyError) as error:
        print(f"NOT CHECKED: {type(error).__name__}")
        return 2
    if not control:
        print("NOT CHECKED: the database did not know a package that is faulty")
        return 2
    failed = False
    for (name, version), faults in zip(packages, found, strict=True):
        if faults:
            failed |= name not in INSTALLERS
            kind = "installer only" if name in INSTALLERS else "USED BY AVYUKT"
            print(f"{name} {version} ({kind}): {', '.join(faults)}")
    result = "FAULTS FOUND" if failed else "none that AVYUKT uses has a known fault"
    print(f"{len(packages)} packages checked: {result}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
