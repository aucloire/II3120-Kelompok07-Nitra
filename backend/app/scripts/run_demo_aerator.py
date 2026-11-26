"""Acknowledge human-authorized aerator commands in the local software demo."""

import argparse
import json
import time

from app.db import get_sessionmaker
from app.services.demo_aerator import tick


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-simulation", action="store_true",
                        help="Confirm no physical equipment is connected to P001")
    parser.add_argument("--watch", action="store_true", help="Poll for queued commands")
    args = parser.parse_args()
    previous = None
    try:
        while True:
            with get_sessionmaker()() as db:
                try:
                    result = tick(db, confirmed=args.confirm_simulation)
                    db.commit()
                except ValueError as exc:
                    db.rollback()
                    parser.error(str(exc))
            if result != previous:
                print(json.dumps(result), flush=True)
                previous = result
            if not args.watch:
                return
            time.sleep(2)
    except KeyboardInterrupt:
        print("Software controller stopped. No physical equipment was controlled.")


if __name__ == "__main__":
    main()
