from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import event, select
from sqlalchemy.orm import Session
from test_predictions import context as context
from test_predictions import publish, source

from app.models import Prediction, Threshold
from app.schemas.monitoring import ParameterCode
from app.services.predictions import get_latest_predictions


def test_prediction_batch_preserves_order_ties_scope_and_query_count(context):
    _, engine = context
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        for code, bound, value in ((ParameterCode.DO, "4", "5"), (ParameterCode.PH, "7", "8")):
            db.add(Threshold(pond_id="P001", parameter_code=code.value, min_value=Decimal(bound)))
            db.flush()
            publish(db, code=code, value=value, generated_at=now)
        # Give an older-created row the lexicographically larger ID, then
        # ensure created_at wins first and ID breaks the remaining tie.
        current = db.scalars(select(Prediction).where(
            Prediction.pond_id == "P001", Prediction.parameter_code == "DO"
        )).one()
        current.created_at = now
        current.id = "a"
        db.flush()
        for identifier, created, value, pond in (
            ("z", now - timedelta(seconds=1), "2", "P001"),
            ("b", now, "6", "P001"),
            ("other", now, "1", "P002"),
        ):
            db.add(Prediction(id=identifier, pond_id=pond, parameter_code="DO",
                              predicted_value=Decimal(value), generated_at=now,
                              created_at=created, target_at=now + timedelta(hours=1),
                              horizon_minutes=60, model_version="test-do-v1",
                              source_reading_id=(source(db, pond_id=pond) if pond == "P002" else current.source_reading_id),
                              risk_status="normal",
                              min_value_snapshot=Decimal("4")))
        db.commit()
    statements = []

    def count_selects(conn, cursor, statement, parameters, execution_context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        with Session(engine) as db:
            result = get_latest_predictions(db, "P001", None)["predictions"]
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)
    assert [row["parameterCode"] for row in result] == list(ParameterCode)
    assert result[0]["predictedValue"] == 6.0
    assert result[0]["riskStatus"] == "normal"
    assert result[1]["predictedValue"] == 8.0
    assert all(row["predictionStatus"] == "unavailable" for row in result[2:])
    # Pond existence, batched predictions, and batched threshold snapshots.
    assert len(statements) == 3, statements
    with Session(engine) as db:
        assert get_latest_predictions(db, "P001", ParameterCode.DO)["predictions"] == result[:1]
