"""A confirmed date closure and unknown other Mondays, entirely offline."""

from datetime import date
import json
from pathlib import Path

import pytest

from src.catalog import load_catalog
from src.contracts.models import PlanDraft, TripRequest
from src.schedule import check_schedule
from src.schedule.availability import availability

ROOT = Path(__file__).resolve().parents[1]
PLACE_ID = "almaty-botanical-garden"


@pytest.fixture
def selection():
    return load_catalog().search()


def garden(selection):
    return next(p for p in selection.places if p.place_id == PLACE_ID)


@pytest.mark.parametrize("day", ["2026-11-30", "2026-12-14", "2027-01-04", "2027-02-01"])
def test_working_monday_is_unknown_never_open(selection, day):
    result = availability(garden(selection), date.fromisoformat(day))
    assert result["status"] == "unknown"
    assert result["allowed_intervals"] is None


@pytest.mark.parametrize("day, include_unknown, expected", [
    ("2026-12-07", True, False), ("2026-12-07", False, False),
    ("2026-12-14", True, True), ("2026-12-14", False, False),
])
def test_monday_search_candidate_is_not_a_confirmed_opening(day, include_unknown, expected):
    selection = load_catalog().search(query="Ботанический", start_date=day,
                                      include_unknown_hours=include_unknown)
    assert (PLACE_ID in {p.place_id for p in selection.places}) is expected


def test_frozen_dates_do_not_include_first_monday():
    from datetime import timedelta

    cases = json.loads((ROOT / "eval/suite-v1/requests.json").read_text(encoding="utf-8"))
    days = set()
    for case in cases:
        request = TripRequest.model_validate(case["request"])
        days.update(request.start_date + timedelta(days=i)
                    for i in range((request.end_date - request.start_date).days + 1))
    assert days == {date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)}
    assert not any(d.weekday() == 0 and d.day <= 7 for d in days)


def test_confirmed_exception_has_dated_primary_evidence(selection):
    place = garden(selection)
    assert place.opening_hours.weekly["mon"] is None
    assert place.opening_hours.exceptions == {date(2026, 12, 7): []}
    assert availability(place, date(2026, 12, 7)) == {
        "place_id": PLACE_ID, "date": "2026-12-07", "status": "closed", "allowed_intervals": [],
    }
    assert availability(place, date(2026, 12, 14))["status"] == "unknown"
    assert "botanical-closed-20261207" in place.opening_hours.source_ids
    source = next(s for s in selection.sources if s.source_id == "botanical-closed-20261207")
    assert str(source.url) == "https://botsad.kz/ru/news/view/7_dekabrya_sanitarnii_den"
    assert source.checked_at.isoformat() == "2026-12-07T00:40:25+05:00"
    assert source.published_at is None and source.valid_until is None
    assert any(f.entity_id == PLACE_ID and f.field == "opening_hours"
               and "2026-12-07" in f.value for f in source.supports)


@pytest.mark.parametrize("day, expected_status, expected_code", [
    (date(2026, 12, 7), "invalid", "OUTSIDE_OPENING_HOURS"),
    (date(2026, 12, 14), "unknown", "UNKNOWN_OPENING_HOURS"),
])
def test_visit_is_rejected_on_closure_and_unknown_next_monday(selection, day, expected_status, expected_code):
    request = TripRequest.model_validate_json((ROOT / "data/gemini-request.example.json").read_text(encoding="utf-8"))
    request = request.model_copy(update={"start_date": day, "end_date": day, "interests": ["nature"]})
    draft = PlanDraft.model_validate({"days": [{"date": day.isoformat(), "activities": [
        {"activity_id": "garden", "kind": "visit", "place_id": PLACE_ID,
         "start_time": "10:00", "end_time": "11:30", "reason": "Прогулка",
         "source_ids": [], "cost_basis_ids": [garden(selection).entry_price.basis_id]},
    ], "transfers": []}], "assumptions": []})
    result = check_schedule(request, draft, selection)
    assert result.status == expected_status
    assert {issue.code for issue in result.issues} == {expected_code}
