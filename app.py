"""CuraThread entrypoint: prints the Rich Morning Briefing and launches the Daylight Workbench."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from curathread.agent import print_morning_briefing
from curathread.db import get_db_path
from curathread.seed import seed_database


def main() -> None:
    parser = argparse.ArgumentParser(description="CuraThread — Temporal Pharma CI Graph")
    parser.add_argument("--host", default="127.0.0.1", help="Web server host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Web server port (default: 8000)")
    parser.add_argument("--cli-only", action="store_true", help="Print Morning Briefing and exit")
    args = parser.parse_args()

    db_path = get_db_path()
    try:
        if not db_path.exists():
            seed_database(db_path=db_path, reset=True)
        print_morning_briefing(db_path=db_path, host=args.host, port=args.port)
    except Exception as exc:
        msg = str(exc).lower()
        if "lock" in msg or "in use" in msg or "busy" in msg or "cannot access" in msg:
            print(
                f"\n[CuraThread] Notice: '{db_path}' is currently locked by another running instance.\n"
                f"If the server is already running, open http://{args.host}:{args.port} directly, "
                "or stop the other process before restarting.\n"
            )
            sys.exit(1)
        raise

    if not args.cli_only:
        print(f"\nLaunching CuraThread Daylight Workbench at http://{args.host}:{args.port} ...\n")
        uvicorn.run("curathread.web:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
