"""Check evidence boundaries without network access or generated itineraries."""

from datetime import datetime
import json
from pathlib import Path
from urllib.parse import urlparse

import pytest

from src.catalog import load_catalog
from src.catalog.cost_registry import load_cost_registry
from src.contracts.models import PlanDraft, TripRequest
from src.schedule import check_schedule

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def research():
    return json.loads((ROOT / "data/research/2026-12-04-completeness.json").read_text(encoding="utf-8"))


def test_research_has_dated_traceable_sources_and_resolved_references(research):
    assert research["status"] == "research_only_not_runtime"
    sources = {s["source_id"]: s for s in research["sources"]}
    assert len(sources) == len(research["sources"])
    for source in sources.values():
        assert urlparse(source["url"]).scheme == "https"
        assert urlparse(source["url"]).netloc
        checked = datetime.fromisoformat(source["checked_at"])
        assert checked.utcoffset() is not None
        assert checked.date().isoformat() == "2026-12-04"
        assert source["published_at"] is None and source["valid_until"] is None
        assert source["observations"]
    for row in research["food_sets"] + research["ticket_options"] + research["transfer_estimates"]:
        assert len(row["source_ids"]) == len(set(row["source_ids"]))
        assert set(row["source_ids"]) <= sources.keys()


def test_food_is_one_branch_complete_portions_but_not_a_payable_total(research):
    meal, = research["food_sets"]
    assert meal["venue_address"] == "Алматы, 4-й микрорайон, 4/1"
    assert meal["sales_channel"] == "wolt_delivery_menu"
    assert [c["quantity"] for c in meal["components"]] == [1, 1]
    assert meal["components"][0]["portion"] == "250 г"
    assert meal["components"][1]["portion"].startswith("0,5 л")
    assert sum(c["amount_kzt"] * c["quantity"] for c in meal["components"]) == meal["component_subtotal_kzt"] == 1600
    # Delivery fees and the meal's actual location are still unresolved.
    assert meal["mandatory_fees_kzt"] is None
    assert meal["payable_total_kzt"] is None and meal["runtime_amount_kzt"] is None
    assert meal["catalog_place_id"] is None
    food = next(b for b in load_cost_registry()[0] if b.category == "food")
    assert food.kind == "unknown" and food.amount_kzt is None
    assert "cost-tagam-altynsarin-wolt-20261204" in food.source_ids


@pytest.mark.parametrize("place_id", [
    "almaty-central-museum", "almaty-kasteev-museum", "almaty-kunayev-museum",
])
def test_unselected_conditional_admission_is_unknown_not_cheapest_tariff(place_id):
    place = next(p for p in load_catalog().search().places if p.place_id == place_id)
    assert place.entry_price.kind == "unknown"
    assert place.entry_price.amount_kzt is None
    # The observed publication remains traceable even while applicability is unknown.
    assert place.entry_price.source_ids


def test_foreign_and_adult_options_are_distinct_products(research):
    options = research["ticket_options"]
    assert len({o["option_id"] for o in options}) == len(options)
    places = {p.place_id for p in load_catalog().search().places}
    assert all(o["place_id"] in places and not o["eligibility_confirmed_for_request"] for o in options)
    for pid, adult_amount in [("almaty-central-museum", 1500), ("almaty-kasteev-museum", 2000)]:
        tariffs = {o["visitor_category"]: o for o in options if o["place_id"] == pid}
        assert tariffs["adult_not_foreign_tariff"]["reported_amount_kzt"] == adult_amount
        assert tariffs["foreign_citizen"]["reported_amount_kzt"] == 5000
    central = [o for o in options if o["place_id"] == "almaty-central-museum"]
    assert central[0]["admission_scope"] != central[1]["admission_scope"]


def test_zoo_standard_tariff_has_age_boundary_and_separate_dated_evidence(research):
    zoo = next(p for p in load_catalog().search().places if p.place_id == "almaty-zoo")
    assert zoo.entry_price.amount_kzt == 1427
    assert "12+" in zoo.entry_price.assumption
    assert "zoo-tourism-age-20261204" in zoo.entry_price.source_ids
    option = next(o for o in research["ticket_options"] if o["place_id"] == zoo.place_id)
    assert option["visitor_category"] == "standard_age_12_plus"
    assert not option["eligibility_confirmed_for_request"]


def test_transfer_pairs_have_independent_methods_and_no_synthetic_road_distance(research):
    rows = research["transfer_estimates"]
    pairs = {(r["from_place_id"], r["to_place_id"]) for r in rows}
    assert len(pairs) == len(rows)
    places = {p.place_id for p in load_catalog().search().places}
    known = [r for r in rows if r["kind"] != "unknown"]
    assert len(known) == 3
    for row in rows:
        assert {row["from_place_id"], row["to_place_id"]} <= places
        assert row["distance_meters"] is None
        assert row["method"] and row["endpoint_scope"] and row["limitations"]
        assert not row["runtime_enabled"] and not row["applicability_confirmed"]
        if row["kind"] == "unknown":
            assert row["duration_minutes"] is None
            assert row["reported_minutes"] is None
            assert row["editorial_buffer_minutes"] is None
        else:
            assert row["travel_mode"] == "walking" and row["source_ids"]
            assert type(row["duration_minutes"]) is int
            assert row["editorial_buffer_minutes"] > 0
            assert row["duration_minutes"] == row["reported_minutes"] + row["editorial_buffer_minutes"]
    assert ("almaty-arbat", "almaty-panfilov-park") not in pairs
    conflict = next(r for r in rows if r["from_place_id"] == "almaty-arbat")
    assert conflict["kind"] == "unknown"  # Conflicting 9/14/16 minute claims.


def test_published_pair_does_not_silently_enable_schedule_validation():
    selection = load_catalog().search()
    places = {p.place_id: p for p in selection.places}
    a, b = places["almaty-green-bazaar"], places["almaty-panfilov-park"]
    request = TripRequest(schema_version="1.1-draft", city="Almaty", currency="KZT",
                          travelers=1, language="ru", start_date="2026-12-04",
                          end_date="2026-12-04", budget_kzt=10000, interests=["walking"])
    draft = PlanDraft.model_validate({"days": [{"date": "2026-12-04", "activities": [
        {"activity_id": "a", "kind": "visit", "place_id": a.place_id,
         "start_time": "10:00", "end_time": "11:30", "reason": "Прогулка",
         "source_ids": [], "cost_basis_ids": [a.entry_price.basis_id]},
        {"activity_id": "b", "kind": "visit", "place_id": b.place_id,
         "start_time": "12:00", "end_time": "13:30", "reason": "Прогулка",
         "source_ids": [], "cost_basis_ids": [b.entry_price.basis_id]},
    ], "transfers": [{"from_activity_id": "a", "to_activity_id": "b",
        "duration_minutes": 20, "method": "catalog_estimate", "cost_basis_ids": []}]}],
        "assumptions": []})
    result = check_schedule(request, draft, selection)
    assert any(i.code == "UNKNOWN_TRANSFER_TIME" for i in result.issues)
