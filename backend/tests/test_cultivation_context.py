from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.context import WIB, ContextPatch
from app.services.context import _response


def test_stocking_date_and_frequency_validation():
    today = datetime.now(WIB).date()
    payload = ContextPatch(stockingDate=today, feedingFrequencyPerDay=3)
    assert payload.stocking_date == today
    assert payload.feeding_frequency_per_day == 3
    for invalid in ([-1, 25, 2.5, True, "3"]):
        with pytest.raises(ValidationError):
            ContextPatch(feedingFrequencyPerDay=invalid)
    with pytest.raises(ValidationError):
        ContextPatch(stockingDate=today + timedelta(days=1))
    assert ContextPatch(stockingDate=None, feedingFrequencyPerDay=None).model_dump(exclude_unset=True) == {
        "stocking_date": None, "feeding_frequency_per_day": None,
    }


def test_cultivation_day_uses_wib_and_stocking_day_one():
    today = datetime.now(WIB).date()
    pond = SimpleNamespace(id="P001", commodity="udang_vaname")
    context = SimpleNamespace(
        stocking_date=today - timedelta(days=41), feeding_frequency_per_day=3,
        culture_stage="Grow-out", estimated_biomass_kg=850, last_feeding_at=None,
        aerator_status="unknown", aerator_status_source="unavailable", updated_at=None,
    )
    assert _response(pond, context)["cultivationDay"] == 42
    context.stocking_date = today
    assert _response(pond, context)["cultivationDay"] == 1
    assert _response(pond, None)["cultivationDay"] is None
    assert _response(pond, context)["feedingFrequencyPerDay"] == 3
