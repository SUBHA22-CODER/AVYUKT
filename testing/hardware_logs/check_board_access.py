"""Find the UNO Q on the laptop's own network and see whether the login key works.

    .venv\\Scripts\\python testing/hardware_logs/check_board_access.py
    .venv\\Scripts\\python testing/hardware_logs/check_board_access.py --network 192.168.43

Read only. It never asks for or tries a password. The board counts as found only if its
host key is one the laptop already knows. If the login works, scripts/board/audit.sh runs,
which changes nothing. Addresses are not printed in full.
"""

import argparse
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEY = Path.home() / ".ssh" / "avyukt_uno_q"
KNOWN = Path.home() / ".ssh" / "known_hosts"


def own_networks():
    text = subprocess.run(["ipconfig"], capture_output=True, text=True, errors="replace").stdout
    found = re.findall(r"IPv4[^\n]*?: (\d+\.\d+\.\d+)\.\d+", text)
    # Not the virtual networks of VirtualBox, WSL and Docker.
    return [n for n in found if not n.startswith(("192.168.56.", "172."))]


def answers(address):
    try:
        with socket.create_connection((address, 22), 3) as link:
            link.settimeout(3)
            return address, link.recv(80).decode("ascii", "replace").strip()
    except OSError:
        return None


def keys(text):
    return set(re.findall(r"(?:ssh-|ecdsa-)\S+ (\S+)", text))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--network", help="first three numbers, if the board is elsewhere")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(datetime.now().astimezone().isoformat(timespec="seconds"))
    networks = [args.network] if args.network else own_networks()
    with ThreadPoolExecutor(64) as pool:
        found = [a for a in pool.map(answers, [f"{n}.{i}" for n in networks
                                               for i in range(1, 255)]) if a]
    print(f"networks searched: {len(networks)}; devices with SSH: {len(found)}")
    known, board = keys(KNOWN.read_text()) if KNOWN.exists() else set(), None
    for address, banner in found:
        scan = subprocess.run(["ssh-keyscan", "-T", "5", address], capture_output=True, text=True)
        same = bool(keys(scan.stdout) & known)
        print(f"  x.{address.rsplit('.', 1)[1]}: {banner}; known host key: {same}")
        board = address if same else board
    print(f"login key on this laptop: {KEY.exists()}")
    if not board:
        print("RESULT: BLOCKED, the board is not on this network")
        return 1
    if not KEY.exists():
        print("RESULT: BLOCKED, the board answers but there is no login key")
        return 1
    login = subprocess.run(
        ["ssh", "-i", str(KEY), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
         "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new",
         f"arduino@{board}", "sh -s"], input=(ROOT / "scripts/board/audit.sh").read_bytes(),
        capture_output=True)
    if login.returncode:
        reason = login.stderr.decode("utf-8", "replace")[-200:].replace(board, "BOARD")
        print("RESULT: BLOCKED, login refused:", reason)
        return 1
    print(login.stdout.decode("utf-8", "replace").replace(board, "BOARD"))
    print("RESULT: login works")
    return 0


if __name__ == "__main__":
    sys.exit(main())
