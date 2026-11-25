"""Non-destructive, server-controlled provenance for monitoring ingestion.

Validation (plausibility and input shape) remains separate from the verification
of physical units, device calibration, timestamps, and sensor origin. This
module never asserts field validity or changes the accepted sensor values.
"""

from app.models import Measurement, MeasurementEvidence
from app.schemas.monitoring import MeasurementInput, ReadingCreate, SourceType

UNVERIFIED = "unverified"


def make_measurement_evidence(
    measurement: Measurement, submitted: MeasurementInput, payload: ReadingCreate
) -> MeasurementEvidence:
    """Build one immutable-at-ingest sidecar from authenticated request data.

    Decimal text and timezone-offset labels are parsed/canonicalized by
    Pydantic; they are not a byte-exact copy of the original HTTP JSON.
    """
    flags: list[str] = []
    if payload.source_type is SourceType.SIMULATION:
        flags.append("simulated_source")
    if measurement.validation_reason:
        flags.append(measurement.validation_reason)

    if measurement.validation_status == "invalid":
        quality_status = "review_recommended"
    elif payload.source_type is SourceType.SIMULATION:
        quality_status = "simulated"
    else:
        quality_status = "observed_unverified"

    return MeasurementEvidence(
        measurement_id=measurement.id,
        record_kind="direct_input",
        input_decimal_text=str(submitted.value),
        submitted_timestamp_with_offset=payload.recorded_at.isoformat(),
        declared_unit_token=submitted.unit,
        quality_status=quality_status,
        quality_signals=flags,
        physical_unit_verification=UNVERIFIED,
        clock_verification=UNVERIFIED,
        calibration_verification=UNVERIFIED,
        sensor_provenance_verification=UNVERIFIED,
    )
