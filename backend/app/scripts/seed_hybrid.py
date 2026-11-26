"""Register the dedicated hybrid demonstration pond without creating readings."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env
from app.core.hybrid import DEVICE_ID, POND_ID, POND_NAME
from app.db import get_sessionmaker
from app.models import Aerator, Device, Pond


def seed_hybrid(db: Session) -> None:
    pond = db.get(Pond, POND_ID)
    if pond is None:
        db.add(Pond(id=POND_ID, name=POND_NAME, commodity="udang_vaname"))
        db.flush()
    elif pond.name != POND_NAME or not pond.is_active:
        raise ValueError("Reserved demonstration pond conflicts with an existing pond")
    device = db.get(Device, DEVICE_ID)
    if device is None:
        db.add(Device(id=DEVICE_ID, pond_id=POND_ID, name="ESP32 pH and temperature"))
    elif device.pond_id != POND_ID or not device.is_active:
        raise ValueError("Reserved demonstration device conflicts with an existing device")
    if db.scalar(select(Aerator.id).where(Aerator.pond_id == POND_ID).limit(1)) is not None:
        raise ValueError("The hybrid demonstration must not have a registered aerator")
    db.commit()


def main() -> None:
    if app_env() != "development":
        raise SystemExit("Hybrid demonstration registration requires APP_ENV=development")
    with get_sessionmaker()() as db:
        try:
            seed_hybrid(db)
        except Exception:
            db.rollback()
            raise
    print(f"Demonstration pond ready: {POND_ID}; physical device: {DEVICE_ID}; no aerator")


if __name__ == "__main__":
    main()
