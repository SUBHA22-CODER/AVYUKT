"""Open the rider app and the dashboard in a real browser and check every state.

    python scripts/run_browser_tests.py                           # about a minute
    python scripts/run_browser_tests.py --screenshots clips/browser

Needs Node.js and an installed Chrome or Edge, which runs without a window and with
its own empty profile. It can reach this computer only. No GPS, sound or vibration is
used: the pages meet stand-ins, so this says nothing about a real phone.
"""

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from run_demo import ROOT, demo_database, python, wait_until_up


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8160)
    parser.add_argument("--database", help="PostgreSQL server to use instead of a SQLite file")
    parser.add_argument("--screenshots", type=Path, help="folder for pictures of the pages")
    parser.add_argument("--only", help="run the tests whose name matches this pattern")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        with demo_database(args.database, Path(folder) / "test.db") as database:
            return run(args, database)


def run(args, database) -> int:
    base = f"http://127.0.0.1:{args.port}"
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    backend = python(
        "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
        "--port", str(args.port), "--no-access-log", "--log-level", "warning", cwd="backend",
        AVYUKT_NODE_KEYS=f"NODE-01={key}", AVYUKT_ADMIN_TOKEN=admin, AVYUKT_DATABASE=database,
        AVYUKT_LOG_FORMAT="text")
    try:
        wait_until_up(base, backend)
        extra = {"AVYUKT_BASE": base, "AVYUKT_TEST_NODE_KEY": key, "AVYUKT_TEST_ADMIN": admin}
        if args.screenshots:
            extra["AVYUKT_SCREENSHOTS"] = str(args.screenshots.resolve())
        return subprocess.run(
            ["node", "--test", "--test-reporter=spec",
             *([f"--test-name-pattern={args.only}"] if args.only else []),
             "tests/browser/pages.test.mjs"],
            cwd=ROOT, env=os.environ | extra).returncode
    finally:
        backend.terminate()
        backend.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
