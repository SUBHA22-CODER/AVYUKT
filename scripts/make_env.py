"""Write a .env file with random keys for docker compose. Never replaces an existing one."""

import argparse
import secrets
import sys
from pathlib import Path


def contents(node_id="NODE-01", port=8010) -> str:
    key = lambda: secrets.token_urlsafe(24)  # noqa: E731
    return (
        "# Made by scripts/make_env.py. Never commit this file.\n"
        f"AVYUKT_NODE_KEYS={node_id}={key()}\n"
        f"AVYUKT_ADMIN_TOKEN={key()}\n"
        f"AVYUKT_DB_PASSWORD={secrets.token_hex(24)}\n"
        f"AVYUKT_PORT={port}\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parents[1] / ".env")
    args = parser.parse_args()
    try:
        with args.file.open("x", encoding="utf-8", newline="\n") as file:
            file.write(contents())
    except FileExistsError:
        print(f"{args.file} already exists and was not changed", file=sys.stderr)
        return 1
    print(f"wrote {args.file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
