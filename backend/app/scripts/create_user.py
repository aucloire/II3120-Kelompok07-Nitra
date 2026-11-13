import argparse
import getpass
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db import get_engine
from app.models.users import AppUser


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", required=True)
    parser.add_argument("--role", choices=["manager", "operator"], required=True)
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()

    username = args.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,79}", username):
        parser.error("Username must contain 3-80 lowercase alphanumeric/._- characters")
    password = getpass.getpass("Password: ")
    repeat = getpass.getpass("Repeat password: ")
    if password != repeat:
        parser.error("Passwords do not match")
    try:
        encoded = hash_password(password)
    except ValueError as exc:
        parser.error(str(exc))

    with Session(get_engine()) as db:
        existing = db.scalar(select(AppUser).where(AppUser.username == username))
        if existing is not None:
            if not args.reset_password:
                parser.error("User exists; use --reset-password to change credentials")
            existing.password_hash = encoded
            existing.role = args.role
            existing.is_active = True
        else:
            db.add(AppUser(username=username, role=args.role, password_hash=encoded))
        db.commit()
    print(f"User {username} configured with role {args.role}")


if __name__ == "__main__":
    main()
