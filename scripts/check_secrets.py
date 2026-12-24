"""Fail if a file tracked by git appears to contain a secret.

    python scripts/check_secrets.py

It knows a few common shapes only. It does not replace care or key rotation.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_PATTERNS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{36}",
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "AVYUKT key": r"AVYUKT_(?:NODE_KEYS?|ADMIN_TOKEN)\W{1,6}(?<!\$\{)(?:[\w.-]+=)?"
                  r"(?!replace-with|your-)[A-Za-z0-9_-]{16,}",
    # Allowed: a ${VARIABLE}, and the throwaway test database on this computer.
    "password in an address": r"://(?!test:" r"test@127\.0\.0\.1:)[^/\s:@'\"<>]+:"
                              r"(?!\$\{\w+(?::\?)?\}@)[^/\s@'\"<>]+@",
}
# These files contain made-up credentials to test that they are hidden.
_ALLOWED = {"edge/tests/test_reader.py"}


def find(text: str) -> list[tuple[int, str]]:
    """Line numbers and kinds. The secret itself is never returned."""
    return [
        (number, kind)
        for number, line in enumerate(text.splitlines(), 1)
        for kind, pattern in _PATTERNS.items() if re.search(pattern, line)
    ]


def main() -> int:
    names = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
    ).stdout.decode().split("\0")
    problems = 0
    for name in filter(None, names):
        path = ROOT / name
        if name in _ALLOWED or not path.is_file():
            continue
        for line, kind in find(path.read_bytes().decode("utf-8", "ignore")):
            print(f"{name}:{line}: possible {kind}")
            problems += 1
    print(f"{len(names) - 1} files checked, {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
