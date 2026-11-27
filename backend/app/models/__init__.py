"""Import ORM models so Alembic can discover all tables."""

from app.models.actions import ActionEvent, TreatmentAction
from app.models.aerators import Aerator, AeratorCommand, AeratorCommandEvent
from app.models.alerts import Alert
from app.models.context import PondContext
from app.models.invitations import RegistrationInvitation
from app.models.monitoring import Device, Measurement, MeasurementEvidence, Pond, Reading, Threshold
from app.models.notifications import NotificationRead
from app.models.predictions import Prediction
from app.models.simulation_state import SimulationState
from app.models.users import AppUser

__all__ = [
    "ActionEvent", "TreatmentAction", "Aerator", "AeratorCommand", "AeratorCommandEvent",
    "Alert", "Pond", "PondContext", "Device", "Reading", "Measurement", "MeasurementEvidence", "Threshold",
    "Prediction", "AppUser", "NotificationRead", "RegistrationInvitation", "SimulationState",
]
