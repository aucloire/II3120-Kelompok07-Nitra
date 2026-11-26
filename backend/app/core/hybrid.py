from app.schemas.monitoring import ParameterCode, ReadingCreate, SourceType

POND_ID = "P-HYBRID"
DEVICE_ID = "SEN-HYBRID-001"
DO_SOURCE_ID = "SIM-DO-001"
POND_NAME = "Nitrá Hybrid Demonstration (synthetic DO)"


def allowed_hybrid_reading(pond_id: str, payload: ReadingCreate) -> bool:
    if pond_id != POND_ID:
        return payload.device_id != DEVICE_ID and payload.source_identifier != DO_SOURCE_ID
    codes = {item.parameter_code for item in payload.measurements}
    if payload.source_type is SourceType.IOT:
        return payload.device_id == DEVICE_ID and bool(codes) and codes <= {
            ParameterCode.PH, ParameterCode.TEMPERATURE
        }
    return (
        payload.source_type is SourceType.SIMULATION
        and payload.source_identifier == DO_SOURCE_ID
        and codes == {ParameterCode.DO}
    )
