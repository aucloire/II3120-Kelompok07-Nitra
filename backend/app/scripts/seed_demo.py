"""Idempotently create demo pond and registered device without fabricating readings."""

from sqlalchemy.orm import Session

from app.core.config import app_env
from app.db import get_sessionmaker
from app.models import Aerator, Device, Pond


def seed_demo(db: Session) -> None:
    pond = db.get(Pond, "P001")
    if pond is None:
        db.add(Pond(id="P001", name="Kolam A (Demo)", commodity="udang_vaname"))
        db.flush()

    device = db.get(Device, "SEN-001")
    if device is None:
        db.add(Device(id="SEN-001", pond_id="P001", name="ESP32 Demonstrator"))
    elif device.pond_id != "P001":
        raise ValueError("SEN-001 exists but belongs to another pond; seed stopped")

    aerator = db.get(Aerator, "AER-001")
    if aerator is None:
        db.add(Aerator(id="AER-001", pond_id="P001", name="Aerator Demo (unconnected)"))
    elif aerator.pond_id != "P001":
        raise ValueError("AER-001 exists but belongs to another pond; seed stopped")

    db.commit()


def main() -> None:
    if app_env() != "development":
        raise SystemExit("Demo seeding is permitted only when APP_ENV=development")
    with get_sessionmaker()() as db:
        try:
            seed_demo(db)
        except Exception:
            db.rollback()
            raise
    print("Demo seed ready: pond P001, device SEN-001, aerator AER-001 (unconnected).")


if __name__ == "__main__":
    main()
