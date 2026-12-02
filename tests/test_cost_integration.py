"""Offline cost integration with real registry facts and synthetic model replies."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from src.ai.gemini import PlannerError, Settings, build_prompt, validate_draft
from src.budget import calculate_budget
from src.catalog import CatalogError, CatalogSelection, load_catalog
from src.contracts.models import TripRequest, TripResult
from src.planner.service import plan_trip

ROOT = Path(__file__).resolve().parents[1]
FILES = ("places.json", "sources.json", "cost-bases.json", "cost-basis-sources.json")


@pytest.fixture
def snapshot(tmp_path):
    for filename in FILES:
        (tmp_path / filename).write_bytes((ROOT / "data" / filename).read_bytes())
    return tmp_path


def edit(root, filename, change):
    path = root / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def scenario():
    request = TripRequest.model_validate_json((ROOT / "data/gemini-request.example.json").read_text(encoding="utf-8"))
    catalog = load_catalog()
    selection = catalog.search(interests=request.interests, start_date=request.start_date,
                               end_date=request.end_date)
    place = next(p for p in selection.places if p.place_id == "almaty-central-museum")
    food, bus = selection.cost_bases
    raw = {"days": [{"date": str(request.start_date), "activities": [
        {"activity_id": "visit", "kind": "visit", "place_id": place.place_id,
         "start_time": "10:00", "end_time": "11:30", "reason": "taxi price claim",
         "source_ids": place.fact_source_ids["name"], "cost_basis_ids": [place.entry_price.basis_id]},
        {"activity_id": "lunch", "kind": "meal", "place_id": None,
         "start_time": "12:00", "end_time": "12:45", "reason": "whole day covered",
         "source_ids": [], "cost_basis_ids": [food.basis_id]},
    ], "transfers": [{"from_activity_id": "visit", "to_activity_id": "lunch",
                      "method": "unknown", "duration_minutes": None,
                      "cost_basis_ids": [bus.basis_id]}]}], "assumptions": ["metro fare"]}
    return request, catalog, selection, raw


def test_selection_contains_registry_for_non_food_interests_and_is_detached():
    catalog = load_catalog()
    selection = catalog.search(interests=["nature"])
    assert {b.category for b in selection.cost_bases} == {"food", "transport"}
    ids = {b.basis_id for b in selection.cost_bases}
    assert {s.source_id for s in selection.sources if any(f.entity_id in ids for f in s.supports)} == {
        sid for b in selection.cost_bases for sid in b.source_ids}
    selection.cost_bases[0].assumption = "mutated"
    selection.cost_bases[0].source_ids.clear()
    assert catalog.search().cost_bases[0].source_ids
    assert catalog.search().cost_bases[0].assumption != "mutated"
    assert catalog.search(query="no-such-place").cost_bases == ()


def test_legacy_files_and_positional_selection_keep_original_hash():
    root = ROOT / "tests/fixtures/catalog-2026-11-16"
    selection = load_catalog(root).search()
    expected = "sha256:" + hashlib.sha256(b"\0".join((root / f).read_bytes() for f in FILES[:2])).hexdigest()
    assert selection.catalog_version == expected
    assert selection.cost_bases == () and len(selection.sources) == 13
    assert CatalogSelection(selection.places, selection.sources, expected).cost_bases == ()


@pytest.mark.parametrize("filename", FILES[2:])
def test_each_cost_file_changes_snapshot_version(snapshot, filename):
    before = load_catalog(snapshot).version
    field = "assumption" if filename == "cost-bases.json" else "title"
    edit(snapshot, filename, lambda data: data[0].update({field: "Synthetic changed metadata"}))
    assert load_catalog(snapshot).version != before


@pytest.mark.parametrize("filename", FILES[2:])
@pytest.mark.parametrize("damage", ["missing", "json", "encoding", "directory"])
def test_partial_or_damaged_registry_is_never_ignored(snapshot, filename, damage):
    path = snapshot / filename
    if damage in {"missing", "directory"}:
        path.unlink()
        if damage == "directory":
            path.mkdir()
    else:
        path.write_bytes(b"[" if damage == "json" else b"\xff")
    with pytest.raises(CatalogError):
        load_catalog(snapshot)


@pytest.mark.parametrize("collision", ["place", "entry", "source"])
def test_registry_collisions_with_existing_catalogue_fail(snapshot, collision):
    places = json.loads((snapshot / FILES[0]).read_text(encoding="utf-8"))
    if collision == "source":
        sid = json.loads((snapshot / FILES[1]).read_text(encoding="utf-8"))[0]["source_id"]
        edit(snapshot, FILES[2], lambda data: data[1].update(source_ids=[sid]))
        edit(snapshot, FILES[3], lambda data: data[-1].update(source_id=sid))
    else:
        bid = places[0]["place_id"] if collision == "place" else places[0]["entry_price"]["basis_id"]
        edit(snapshot, FILES[2], lambda data: data[1].update(basis_id=bid))
        edit(snapshot, FILES[3], lambda data: data[-1]["supports"][0].update(entity_id=bid))
    with pytest.raises(CatalogError):
        load_catalog(snapshot)


def test_prompt_contains_units_limits_sources_and_unknown_prices(scenario):
    request, _, selection, _ = scenario
    prompt = build_prompt(request, selection, False)
    assert '"amount_kzt": null' in prompt and '"editorial_estimate"' in prompt
    assert all(b.basis_id in prompt and b.assumption in prompt for b in selection.cost_bases)
    assert "не такси" in prompt and "duration_minutes=null" in prompt
    assert "не объявляй полноту дневного питания" in prompt


@pytest.mark.parametrize("owner,ids", [
    ("meal", ["absent"]), ("meal", ["bus"]), ("meal", ["entry"]),
    ("meal", ["food", "food"]), ("transfer", ["absent"]),
    ("transfer", ["food"]), ("transfer", ["entry"]), ("transfer", ["bus", "bus"]),
])
def test_wrong_or_duplicate_cost_ids_rejected(scenario, owner, ids):
    request, _, selection, raw = scenario
    mapping = {"food": selection.cost_bases[0].basis_id, "bus": selection.cost_bases[1].basis_id,
               "entry": raw["days"][0]["activities"][0]["cost_basis_ids"][0]}
    target = raw["days"][0]["activities"][1] if owner == "meal" else raw["days"][0]["transfers"][0]
    target["cost_basis_ids"] = [mapping.get(bid, bid) for bid in ids]
    with pytest.raises(PlannerError, match="INVALID_RESPONSE"):
        validate_draft(json.dumps(raw), request, selection, defer_schedule=True)


@pytest.mark.parametrize("kind", ["valid", "foreign", "duplicate"])
def test_meal_sources_are_only_evidence_of_its_basis(scenario, kind):
    request, _, selection, raw = scenario
    meal = raw["days"][0]["activities"][1]
    valid = selection.cost_bases[0].source_ids[0]
    meal["source_ids"] = [valid] if kind == "valid" else ([valid, valid] if kind == "duplicate" else selection.cost_bases[1].source_ids)
    if kind == "valid":
        assert validate_draft(json.dumps(raw), request, selection).days[0].activities[1].source_ids == [valid]
    else:
        with pytest.raises(PlannerError):
            validate_draft(json.dumps(raw), request, selection)


def test_break_cost_and_claimed_transfer_mode_or_time_rejected(scenario):
    request, _, selection, raw = scenario
    for update in ({"method": "catalog_estimate", "duration_minutes": 10}, {"mode": "taxi"}, {"mode": "metro"}):
        changed = deepcopy(raw)
        changed["days"][0]["transfers"][0].update(update)
        with pytest.raises(PlannerError):
            validate_draft(json.dumps(changed), request, selection, defer_schedule=True)
    raw["days"][0]["activities"][1]["kind"] = "break"
    with pytest.raises(PlannerError):
        validate_draft(json.dumps(raw), request, selection)


def test_existing_budget_counts_reserve_per_segment_without_filling_food(scenario):
    request, _, selection, raw = scenario
    draft = validate_draft(json.dumps(raw), request, selection)
    bases = [p.entry_price for p in selection.places] + list(selection.cost_bases)
    budget = calculate_budget(request, draft, bases)
    food = next(i for i in budget.items if i.category == "food")
    bus = next(i for i in budget.items if i.category == "transport")
    assert food.amount_kzt is None and food.kind == "unknown" and food.assumption
    assert bus.amount_kzt == 240 and bus.quantity == 1 and bus.kind == "editorial_estimate"
    assert bus.assumption == selection.cost_bases[1].assumption
    assert bus.source_ids == selection.cost_bases[1].source_ids
    assert budget.known_subtotal_kzt == sum(i.amount_kzt for i in budget.items if i.amount_kzt is not None)
    assert budget.total_estimate_kzt is None and budget.budget_status == "unknown"


def test_service_preserves_registry_and_used_sources_but_not_model_claims(scenario):
    request, catalog, selection, raw = scenario
    result = plan_trip(request, catalog=catalog, settings=Settings("synthetic"),
                       transport=lambda *_: json.dumps(raw))
    TripResult.model_validate_json(result.model_dump_json())
    assert result.status == "partial" and result.metadata.attempts == 1
    assert result.metadata.catalog_version == catalog.version
    assert result.schedule_check.status == "unknown"
    assert any(i.code == "UNKNOWN_TRANSFER_TIME" for i in result.schedule_check.issues)
    transfer = result.itinerary[0].transfers[0]
    assert transfer.method == "unknown" and transfer.duration_minutes is None
    assert result.itinerary[0].total_estimate_kzt is None
    assert result.itinerary[0].known_subtotal_kzt == result.budget.known_subtotal_kzt
    assert {s.source_id for s in result.sources}.issuperset(sid for b in selection.cost_bases for sid in b.source_ids)
    assert all(s in selection.sources for s in result.sources)
    meal = result.itinerary[0].activities[1]
    food = next(i for i in result.budget.items if i.category == "food")
    bus = next(i for i in result.budget.items if i.category == "transport")
    assert meal.cost_item_ids == [food.cost_item_id]
    assert food.assumption == selection.cost_bases[0].assumption and food.amount_kzt is None
    assert bus.amount_kzt == 240 and bus.assumption == selection.cost_bases[1].assumption
    assert {"FOOD_COVERAGE_UNVERIFIED", "TRANSPORT_RESERVE"} <= {n.code for n in result.warnings}
    assert "whole day covered" not in result.model_dump_json() and "taxi price claim" not in result.model_dump_json()


def test_bad_json_bad_category_and_valid_reply_share_three_attempts(scenario):
    request, catalog, _, raw = scenario
    bad = deepcopy(raw)
    bad["days"][0]["activities"][1]["cost_basis_ids"] = raw["days"][0]["transfers"][0]["cost_basis_ids"]
    replies = iter(["not json", json.dumps(bad), json.dumps(raw)])
    calls = []
    def provider(*args):
        calls.append(args)
        return next(replies)
    result = plan_trip(request, catalog=catalog, settings=Settings("synthetic"), transport=provider)
    assert result.status == "partial" and result.metadata.attempts == len(calls) == 3


def test_over_budget_feedback_includes_reserve_and_stops_at_three(scenario):
    request, catalog, _, raw = scenario
    request = request.model_copy(update={"budget_kzt": 1})
    prompts = []
    def provider(_, prompt, __):
        prompts.append(prompt)
        return json.dumps(raw)
    result = plan_trip(request, catalog=catalog, settings=Settings("synthetic"), transport=provider)
    assert len(prompts) == result.metadata.attempts == 3
    assert "OVER_BUDGET" in prompts[1] and '"amount_kzt": 240' in prompts[1]
    assert result.status == "service_error" and result.itinerary is None
    assert result.errors[0].code == "PLANNING_ATTEMPTS_EXHAUSTED"


def test_bad_registry_is_service_data_error_before_provider(snapshot, scenario, monkeypatch):
    import src.planner.service as service
    (snapshot / "cost-bases.json").write_text("broken", encoding="utf-8")
    monkeypatch.setattr(service, "load_catalog", lambda: load_catalog(snapshot))
    def forbidden(*_):
        pytest.fail("provider must not be called on damaged data")
    result = plan_trip(scenario[0], settings=Settings("synthetic"), transport=forbidden)
    assert result.status == "service_error" and result.metadata.attempts == 0
    assert result.errors[0].code == "DATA_ERROR" and result.budget is None


def test_reserve_is_counted_for_each_segment_and_sources_are_deduplicated(scenario):
    request, catalog, _, raw = scenario
    day = raw["days"][0]
    day["activities"].append({"activity_id": "rest", "kind": "break", "place_id": None,
                              "start_time": "13:15", "end_time": "13:30", "reason": "rest",
                              "source_ids": [], "cost_basis_ids": []})
    day["transfers"].append(dict(day["transfers"][0], from_activity_id="lunch", to_activity_id="rest"))
    result = plan_trip(request, catalog=catalog, settings=Settings("synthetic"),
                       transport=lambda *_: json.dumps(raw))
    assert result.status == "partial"
    bus_items = [i for i in result.budget.items if i.category == "transport"]
    assert len(bus_items) == 2 and sum(i.amount_kzt for i in bus_items) == 480
    assert {(i.from_activity_id, i.to_activity_id) for i in bus_items} == {("visit", "lunch"), ("lunch", "rest")}
    assert len(result.sources) == len({s.source_id for s in result.sources})


def test_empty_cost_references_keep_unknowns_and_exclude_unused_sources(scenario):
    request, catalog, _, raw = scenario
    raw["days"][0]["activities"][1]["cost_basis_ids"] = []
    raw["days"][0]["transfers"][0]["cost_basis_ids"] = []
    result = plan_trip(request, catalog=catalog, settings=Settings("synthetic"),
                       transport=lambda *_: json.dumps(raw))
    assert result.status == "partial"
    assert all(i.amount_kzt is None for i in result.budget.items if i.category in {"food", "transport"})
    assert not any(s.source_id.startswith("cost-") for s in result.sources)
