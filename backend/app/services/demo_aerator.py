"""A local software controller for the reserved synthetic demonstration aerator."""

import os
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env, hosted_enabled, validate_hosted_config
from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID
from app.models import Aerator, AeratorCommand, AeratorCommandEvent, Pond, Reading, SimulationState
from app.services.aerators import PENDING_STATUSES, _expire_commands, _require_aerator

AERATOR_ID = "AER-001"
ORIGINAL_NAME = "Aerator Demo (unconnected)"
SIMULATED_NAME = "Aerator Demo (software simulator)"


def safe_demo_aerator(aerator: Aerator) -> bool:
    """Accept only an unconnected device or explicitly marked software state."""
    if (aerator.id != AERATOR_ID or aerator.pond_id != DEMO_POND_ID
            or not aerator.is_active or aerator.physical_state_verified
            or aerator.connection_status not in {"unknown", "disconnected"}):
        return False
    if aerator.confirmation_level == "unavailable" and aerator.reported_state == "unknown":
        return True
    return (aerator.name == SIMULATED_NAME and aerator.connection_status == "disconnected"
            and aerator.confirmation_level == "controller_reported"
            and aerator.reported_state in {"on", "off"})


def tick(db: Session, *, confirmed: bool, hosted: bool = False) -> dict:
    """Advance one authorized command transition. The caller commits the transaction.

    The simulator has no hardware interface. It does not write readings, choose
    treatments, complete actions or infer a change in dissolved oxygen.
    """
    if hosted:
        validate_hosted_config()
    local_allowed = (app_env() == "development"
                     and os.getenv("NITRA_ENABLE_DEMO_FORECASTS") == "1")
    hosted_allowed = (hosted and hosted_enabled()
                      and db.get(SimulationState, DEMO_POND_ID) is not None)
    if not confirmed or not (hosted_allowed if hosted else local_allowed):
        raise ValueError(
            "Requires explicit simulation confirmation and either development demonstration mode "
            "or authorized hosted simulation"
        )
    pond = db.scalar(select(Pond).where(Pond.id == DEMO_POND_ID).with_for_update(key_share=hosted))
    if pond is None or not pond.is_active or pond.name != DEMO_POND_NAME:
        raise ValueError("Requires the original active P001 demonstration pond")
    aerator = _require_aerator(db, DEMO_POND_ID, AERATOR_ID)
    aerators = db.scalars(select(Aerator.id).where(Aerator.pond_id == DEMO_POND_ID)).all()
    if (aerators != [AERATOR_ID] or not safe_demo_aerator(aerator)
            or aerator.name not in {ORIGINAL_NAME, SIMULATED_NAME}):
        raise ValueError("Requires the reserved unconnected demonstration aerator")
    if db.scalar(select(Reading.id).where(
        Reading.pond_id == DEMO_POND_ID, Reading.source_type != "simulation"
    ).limit(1)) is not None:
        raise ValueError("Refusing a pond with non-synthetic measurement history")
    if db.scalar(select(Reading.id).where(
        Reading.pond_id == DEMO_POND_ID, Reading.source_type == "simulation",
        Reading.source_identifier == DEMO_SOURCE_ID,
    ).limit(1)) is None:
        raise ValueError("Seed the synthetic P001 history before running the controller")
    # Mark the reserved software controller, without claiming a physical link.
    aerator.name = SIMULATED_NAME
    aerator.connection_status = "disconnected"
    now = datetime.now(timezone.utc)
    expired = _expire_commands(db, AERATOR_ID, now)
    command = db.scalar(select(AeratorCommand).where(
        AeratorCommand.pond_id == DEMO_POND_ID, AeratorCommand.aerator_id == AERATOR_ID,
        AeratorCommand.command_status.in_(PENDING_STATUSES),
    ).with_for_update())
    result = {"pondId": DEMO_POND_ID, "aeratorId": AERATOR_ID,
              "scope": "software_simulation_only", "physicalStateVerified": False}
    if command is None:
        db.flush()
        return {**result, "status": "expired" if expired else "idle",
                "reportedState": aerator.reported_state}
    # Only existing human-authorized requests can be acknowledged.
    origin = db.scalar(select(AeratorCommandEvent).where(
        AeratorCommandEvent.command_id == command.id,
        AeratorCommandEvent.status == "queued",
    ).order_by(AeratorCommandEvent.id).limit(1))
    if origin is None or origin.actor_role not in {"manager", "manager_key", "operator"}:
        raise ValueError("Command lacks an authorized human request event")
    if command.command_status == "queued":
        command.command_status = "dispatched"
    else:
        command.command_status = "executed"
        command.confirmation_level = "controller_reported"
        aerator.reported_state = command.target_state
        aerator.last_reported_at = now
        aerator.confirmation_level = "controller_reported"
    command.updated_at = now
    db.add(AeratorCommandEvent(command_id=command.id, status=command.command_status,
                               actor_role="controller", created_at=now))
    db.flush()
    return {**result, "status": command.command_status, "commandId": command.id,
            "targetState": command.target_state, "reportedState": aerator.reported_state}
