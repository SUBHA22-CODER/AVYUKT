"""Connect a real phone camera to the running dashboard. Processed on this computer.

    python scripts/connect_phone.py

First start scripts/run_dashboard.py. Run this in your own PowerShell window: it asks for
the address that the app IP Webcam shows, the user name and the password. The password is
not displayed, not saved and never leaves this computer except to the phone. The stream is
checked first. Then the camera program runs until Ctrl+C, and phone positions are accepted.
"""

import argparse
import getpass
import json
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote

from run_dashboard import KEYS, MODEL, WORK
from run_demo import call, python

ANSWERS = {401: "The phone refused the user name or password.",
           404: "The phone answers, but has no video there. Is the app really IP Webcam?"}


def address_of(text: str) -> tuple[str, int]:
    """Host and port from what the app shows, with or without http:// and a path."""
    found = re.fullmatch(r"\s*(?:https?://)?([A-Za-z0-9.-]+)(?::(\d{1,5}))?(?:/\S*)?\s*", text)
    if not found or not 0 < int(found[2] or 8080) < 65536:
        raise ValueError("that is not an address like 192.168.43.1:8080")
    return found[1], int(found[2] or 8080)


def stream_url(host, port, user, password) -> str:
    login = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
    return f"http://{login}{host}:{port}/video"  # IP Webcam's MJPEG stream


def problem_with(host, port, user, password) -> str | None:
    """Ask once and say in plain words what is wrong. Never repeats the password."""
    url = f"http://{host}:{port}/video"
    logins = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    logins.add_password(None, url, user, password)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPBasicAuthHandler(logins),
        urllib.request.HTTPDigestAuthHandler(logins))
    try:
        with opener.open(url, timeout=6) as answer:
            kind = answer.headers.get("Content-Type", "")
            return None if "multipart" in kind else f"That is no video stream, but {kind[:40]!r}."
    except urllib.error.HTTPError as error:
        return ANSWERS.get(error.code, f"The phone answered with error {error.code}.")
    except (OSError, ValueError) as error:
        return (f"The phone does not answer ({type(error).__name__}). Same Wi-Fi? "
                "Is 'Start server' running in the app?")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dashboard-port", type=int, default=8010)
    parser.add_argument("--phone-port", type=int, default=8070, help="for the phone's positions")
    parser.add_argument("--check-only", action="store_true", help="30 s stream check, then stop")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        raise SystemExit("run this in your own PowerShell window, it asks for a password")
    base = f"http://127.0.0.1:{args.dashboard_port}"
    try:
        call(f"{base}/api/v1/health")
    except OSError:
        raise SystemExit("the dashboard is not running; start scripts/run_dashboard.py") from None
    try:
        host, port = address_of(input("Address shown in IP Webcam (like 192.168.43.1:8080): "))
    except ValueError as error:
        raise SystemExit(str(error)) from None
    user = input("User name: ").strip()
    password = getpass.getpass("Password (not displayed): ")
    if problem := problem_with(host, port, user, password):
        raise SystemExit(problem)
    url = stream_url(host, port, user, password)
    print("The stream answers. Measuring it for 30 seconds.", flush=True)
    check = python("-m", "avyukt_edge.check_camera", "--seconds", "30", cwd="edge",
                   AVYUKT_CAMERA_URL=url)
    if check.wait() or args.check_only:
        return check.returncode
    return run(args, base, url)


def run(args, base, url):
    keys, location = json.loads(KEYS.read_text()), WORK / "phone-location.json"
    location.unlink(missing_ok=True)
    settings = WORK / "PHONE-01.json"
    settings.write_text(json.dumps({
        "node_id": "PHONE-01", "mode": "mobile", "camera_id": "phone-1", "sample_fps": 5,
        "label": "Phone camera", "backend_url": base, "model": str(MODEL),
        "camera_measured": False, "location_file": str(location)}))
    token_file = WORK / "phone-token.txt"
    if not token_file.is_file():
        import secrets
        token_file.write_text(secrets.token_urlsafe(18))
    token = token_file.read_text().strip()
    processes = []
    try:
        processes.append(python(
            "-m", "avyukt_edge.receive_location", "--output", str(location), "--host", "0.0.0.0",
            "--port", str(args.phone_port), cwd="edge", AVYUKT_PHONE_TOKEN=token))
        processes.append(python("-m", "avyukt_edge.node", "--config", str(settings), cwd="edge",
                                AVYUKT_NODE_KEY=keys["PHONE-01"], AVYUKT_CAMERA_URL=url))
        print(f"Connected. Dashboard: {base}/console, group LIVE. Processed on this computer.\n"
              f"Positions: port {args.phone_port}, token in {token_file}\nCtrl+C disconnects.",
              flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        print("a program stopped by itself", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=10)
        location.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
