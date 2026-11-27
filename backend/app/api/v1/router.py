from fastapi import APIRouter

from app.api.v1.actions import router as actions_router
from app.api.v1.aerators import router as aerators_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.devices import router as devices_router
from app.api.v1.monitoring import router as monitoring_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.pond_context import router as pond_context_router
from app.api.v1.predictions import router as predictions_router
from app.api.v1.simulation import router as simulation_router
from app.api.v1.staff import router as staff_router
from app.api.v1.thresholds import router as thresholds_router

# Public business paths follow the D2 BAB 3.3 contract; technical routes live in main.py.
api_router = APIRouter(prefix="/api/v1")
api_router.include_router(monitoring_router)
api_router.include_router(thresholds_router)
api_router.include_router(alerts_router)
api_router.include_router(actions_router)
api_router.include_router(devices_router)
api_router.include_router(pond_context_router)

api_router.include_router(predictions_router)
api_router.include_router(aerators_router)

api_router.include_router(auth_router)
api_router.include_router(notifications_router)
api_router.include_router(staff_router)
api_router.include_router(simulation_router)
