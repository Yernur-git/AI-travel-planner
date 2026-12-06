"""Offline service integration; no local secrets or real provider calls."""

from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path

import pytest

from src.ai.gemini import PlannerError, Settings
from src.budget import calculate_budget
from src.catalog import Catalog, CatalogError, load_catalog
from src.contracts.models import (
    CostBasis, PlanDraft, ResultMetadata, ScheduleCheck, TripRequest, TripResult,
)
from src.planner import service

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def context(monkeypatch):
    request = TripRequest.model_validate_json(
        (ROOT / "data/gemini-request.example.json").read_text(encoding="utf-8"))
    catalog = load_catalog()
    selection = catalog.search(interests=request.interests, start_date=request.start_date,
                               end_date=request.end_date)
    place = next(p for p in selection.places if p.place_id == "almaty-central-museum")
    raw = {"days": [{"date": str(request.start_date), "activities": [{
        "activity_id": "a1", "kind": "visit", "place_id": place.place_id,
        "start_time": "10:00", "end_time": "11:30", "reason": "untrusted claim",
        "source_ids": place.fact_source_ids["name"],
        "cost_basis_ids": [place.entry_price.basis_id],
    }], "transfers": []}], "assumptions": []}
    day = raw["days"][0]
    day["activities"].append(dict(day["activities"][0], activity_id="meal", kind="meal",
        place_id=None, start_time="12:00", end_time="12:30", source_ids=[], cost_basis_ids=[]))
    day["transfers"] = [{"from_activity_id": "a1", "to_activity_id": "meal",
        "method": "unknown", "duration_minutes": None, "cost_basis_ids": []}]
    monkeypatch.setattr(service, "load_catalog", lambda: catalog)
    monkeypatch.setattr(service, "load_settings", lambda: Settings("synthetic"))
    return request, catalog, raw


def run(context, responses, **kwargs):
    calls = []
    responses = iter(responses)

    def provider(settings, prompt, schema):
        calls.append(prompt)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return json.dumps(response) if isinstance(response, dict) else response

    result = service.plan_trip(context[0], transport=provider, **kwargs)
    assert result.metadata.attempts == len(calls)
    TripResult.model_validate_json(result.model_dump_json())
    return result, calls


def test_default_loaders_partial_and_links(context):
    result, calls = run(context, [context[2]])
    assert result.status == "partial" and len(calls) == 1
    assert result.schedule_check.status == "unknown"
    assert result.budget.total_estimate_kzt is None
    assert any(item.category == "food" and item.amount_kzt is None for item in result.budget.items)
    activity = result.itinerary[0].activities[0]
    place = next(p for p in context[1]._places if p.place_id == activity.place_id)
    assert activity.place_name == place.name
    assert "untrusted" not in activity.reason
    assert set(activity.source_ids) <= {s.source_id for s in result.sources}
    assert set(activity.cost_item_ids) == {item.cost_item_id for item in result.budget.items
                                             if item.activity_id == activity.activity_id}
    assert {s.source_id: str(s.url) for s in result.sources}.items() <= {
        s.source_id: str(s.url) for s in context[1]._sources}.items()
    assert result.itinerary[0].known_subtotal_kzt == result.budget.known_subtotal_kzt
    assert result.itinerary[0].total_estimate_kzt is None
    assert result.metadata.mode == "ai"


def test_unknown_hours_stop(context):
    request, catalog, raw = context
    places = [p.model_copy(update={"opening_hours": None}) for p in catalog._places]
    synthetic = Catalog(places, list(catalog._sources), "synthetic-hours", cost_bases=catalog._cost_bases)
    result, calls = run(context, [raw], catalog=synthetic)
    assert result.status == "partial" and len(calls) == 1
    assert result.schedule_check.status == "unknown"
    assert "UNKNOWN_OPENING_HOURS" in {i.code for i in result.schedule_check.issues}


@pytest.mark.parametrize("code,times", [
    ("VISIT_TOO_SHORT", ("10:00", "10:30")),
    ("OUTSIDE_OPENING_HOURS", ("08:00", "09:30")),
])
def test_schedule_repair(context, code, times):
    bad = deepcopy(context[2])
    bad["days"][0]["activities"][0].update(start_time=times[0], end_time=times[1])
    result, calls = run(context, [bad, context[2]])
    assert result.status == "partial" and len(calls) == 2
    feedback = json.loads(calls[1].splitlines()[-1])["previous_checks"]
    issue = next(i for i in feedback["known_violations"] if i["code"] == code)
    assert issue["activity_id"] == "a1" and issue["date"] == str(context[0].start_date)
    if code == "OUTSIDE_OPENING_HOURS":
        assert issue["place_id"] == "almaty-central-museum"
        assert issue["status"] == "open"
        assert issue["allowed_intervals"] == [{"start_time": "09:00", "end_time": "18:00"}]
        assert issue["proposed_visit"] == {"start_time": times[0], "end_time": times[1]}
    assert feedback["budget"]["total_estimate_kzt"] is None
    assert "synthetic" not in calls[1]


def cheap_draft(context):
    raw = deepcopy(context[2])
    place = next(p for p in context[1]._places if p.place_id == "almaty-panfilov-park")
    raw["days"][0]["activities"][0].update(
        place_id=place.place_id, source_ids=place.fact_source_ids["name"],
        cost_basis_ids=[place.entry_price.basis_id])
    return raw


@pytest.mark.parametrize("repair", [True, False])
def test_over_budget_with_unknown_food(context, repair):
    request = context[0].model_copy(update={"budget_kzt": 1})
    # Use a standard admission: Central Museum now needs a visitor category.
    expensive = deepcopy(context[2])
    place = next(p for p in context[1]._places if p.place_id == "almaty-museum-of-arts")
    assert place.entry_price.amount_kzt == 3000
    expensive["days"][0]["activities"][0].update(
        place_id=place.place_id, source_ids=place.fact_source_ids["name"],
        cost_basis_ids=[place.entry_price.basis_id], start_time="11:00", end_time="12:30")
    expensive["days"][0]["activities"][1].update(start_time="13:00", end_time="13:30")
    ctx = (request, context[1], expensive)
    responses = [expensive, cheap_draft(ctx)] if repair else [expensive] * 3
    result, calls = run(ctx, responses)
    assert result.status == ("partial" if repair else "service_error")
    feedback = json.loads(calls[1].splitlines()[-1])["previous_checks"]
    assert "OVER_BUDGET" in {i["code"] for i in feedback["known_violations"]}
    assert feedback["budget"]["budget_status"] == "over_budget"
    assert feedback["budget"]["total_estimate_kzt"] is None
    if not repair:
        assert len(calls) == 3 and result.itinerary is result.budget is None
        assert result.errors[0].code == "PLANNING_ATTEMPTS_EXHAUSTED"


@pytest.mark.parametrize("last_valid", [True, False])
def test_shared_limit(context, last_valid):
    bad = deepcopy(context[2])
    bad["days"][0]["activities"][0]["end_time"] = "10:30"
    result, calls = run(context, ["{}", bad, context[2] if last_valid else "{}"])
    assert len(calls) == 3
    assert result.status == ("partial" if last_valid else "service_error")
    assert json.loads(calls[1].splitlines()[-1])["response_error"] == "INVALID_RESPONSE"
    assert json.loads(calls[2].splitlines()[-1])["previous_checks"]["known_violations"]
    if not last_valid:
        assert result.errors[0].code == "INVALID_RESPONSE" and result.itinerary is None


@pytest.mark.parametrize("failure", [PlannerError("QUOTA_EXHAUSTED"), RuntimeError("private detail")])
@pytest.mark.parametrize("after_bad", [False, True])
def test_api_errors_stop(context, failure, after_bad):
    result, calls = run(context, (["{}"] if after_bad else []) + [failure])
    assert result.status == "service_error" and len(calls) == (2 if after_bad else 1)
    assert result.itinerary is result.budget is result.schedule_check is None
    assert result.metadata.mode == "ai"
    assert "private detail" not in result.model_dump_json()


@pytest.mark.parametrize("field,value", [("place_id", "invented"), ("source_ids", ["invented"]),
                                        ("cost_basis_ids", ["invented"])])
def test_bad_references_never_displayed(context, field, value):
    bad = deepcopy(context[2])
    bad["days"][0]["activities"][0][field] = value
    result, calls = run(context, [bad] * 3)
    assert result.status == "service_error" and len(calls) == 3
    assert result.itinerary is None and result.sources == []


def test_invalid_request_no_io(context, monkeypatch):
    def forbidden():
        pytest.fail("invalid input must not load files/settings")
    monkeypatch.setattr(service, "load_catalog", forbidden)
    monkeypatch.setattr(service, "load_settings", forbidden)
    for request in [None, {}, context[0].model_copy(update={"budget_kzt": True})]:
        result = service.plan_trip(request)
        assert result.status == "invalid_request" and result.request is None
        assert result.metadata.attempts == 0


@pytest.mark.parametrize("loader,exception", [
    ("load_catalog", CatalogError("private path")),
    ("load_settings", PlannerError("MISSING_API_KEY")),
])
def test_load_errors(context, monkeypatch, loader, exception):
    def fail():
        raise exception
    monkeypatch.setattr(service, loader, fail)
    result = service.plan_trip(context[0])
    assert result.status == "service_error" and result.metadata.attempts == 0
    assert "private path" not in result.model_dump_json()


def test_assembly_complete_budget_and_daily_totals(context):
    # Assembly unit test only: synthetic checks/costs do not describe a real trip.
    request, catalog, raw = context
    draft = PlanDraft.model_validate(raw)
    selection = catalog.search(interests=request.interests)
    food = CostBasis(basis_id="synthetic-food", category="food", amount_kzt=200,
                     kind="editorial_estimate", source_ids=[], assumption="Synthetic test only")
    meal = draft.days[0].activities[0].model_copy(update={
        "activity_id": "meal", "kind": "meal", "place_id": None,
        "source_ids": [], "cost_basis_ids": [food.basis_id],
        "start_time": "12:00", "end_time": "12:30"})
    # A meal-only draft isolates assembly from the current catalogue limitations.
    draft.days[0].activities = [meal]
    draft.days[0].transfers = []
    budget = calculate_budget(request, draft, [food])
    result = service._assemble(request, selection, draft, ScheduleCheck(status="valid", issues=[]),
        budget, ResultMetadata(mode="ai", model="synthetic", attempts=1,
                               catalog_version="synthetic", prompt_version="synthetic"))
    assert result.status == "ok"
    assert result.itinerary[0].total_estimate_kzt == result.budget.total_estimate_kzt == 200


def test_three_days_sums_sources_and_input_unchanged(context):
    request, catalog, raw = context
    request = request.model_copy(update={"end_date": request.start_date + timedelta(days=2)})
    places = [next(p for p in catalog._places if p.place_id == pid) for pid in (
        "almaty-central-museum", "almaty-panfilov-park", "almaty-kasteev-museum")]
    raw = deepcopy(raw)
    template = deepcopy(raw["days"][0])
    raw["days"] = []
    for index, place in enumerate(places):
        day = deepcopy(template)
        day["date"] = str(request.start_date + timedelta(days=index))
        day["activities"][0].update(
            place_id=place.place_id,
            source_ids=place.fact_source_ids["name"], cost_basis_ids=[place.entry_price.basis_id])
        day["activities"][0]["activity_id"] = f"visit_{index}"
        day["activities"][1]["activity_id"] = f"meal_{index}"
        day["transfers"][0].update(from_activity_id=f"visit_{index}", to_activity_id=f"meal_{index}")
        raw["days"].append(day)
    before = deepcopy((request, catalog.search(), raw))
    result, _ = run((request, catalog, raw), [raw])
    assert result.status == "partial"
    assert len(result.itinerary) == 3
    for day in result.itinerary:
        items = [item for item in result.budget.items if item.date == day.date]
        assert day.known_subtotal_kzt == sum(i.amount_kzt for i in items if i.amount_kzt is not None)
        assert day.total_estimate_kzt is None
        for activity in day.activities:
            assert set(activity.cost_item_ids) == {i.cost_item_id for i in items
                                                  if i.activity_id == activity.activity_id}
    assert sum(day.known_subtotal_kzt for day in result.itinerary) == result.budget.known_subtotal_kzt
    assert (request, catalog.search(), raw) == before


def test_unknown_transfer_and_meal_costs(context):
    raw = deepcopy(context[2])
    day = raw["days"][0]
    result, calls = run(context, [raw])
    assert result.status == "partial" and len(calls) == 1
    assert "UNKNOWN_TRANSFER_TIME" in {i.code for i in result.schedule_check.issues}
    transport = next(i for i in result.budget.items if i.category == "transport")
    assert transport.amount_kzt is None
    assert (transport.from_activity_id, transport.to_activity_id) == ("a1", "meal")
    meal = result.itinerary[0].activities[1]
    assert meal.place_name is None
    assert meal.cost_item_ids == [i.cost_item_id for i in result.budget.items if i.activity_id == "meal"]


def test_empty_selection_is_data_error_without_provider_call(context):
    empty = Catalog([], [], "empty-test")
    result, calls = run(context, [], catalog=empty)
    assert result.status == "service_error" and calls == []
    assert result.errors[0].code == "INSUFFICIENT_CATALOG_COVERAGE"
