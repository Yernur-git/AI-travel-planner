"""Offline checks of the current catalogue, not assertions of real-world truth."""

from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from src.catalog import load_catalog
from src.contracts.models import SCHEMA_VERSION


@pytest.fixture
def catalog():
    return load_catalog()


def index(catalog):
    return {p.place_id: p for p in catalog.search().places}


def test_current_snapshot_loads_all_places_and_evidence(catalog):
    selection = catalog.search()
    assert len(selection.places) == 25
    assert len({p.place_id for p in selection.places}) == 25
    entities = ({p.place_id for p in selection.places} | {p.entry_price.basis_id for p in selection.places}
                | {b.basis_id for b in selection.cost_bases})
    sources = {s.source_id: s for s in selection.sources}
    for source in sources.values():
        assert all(f.entity_id in entities for f in source.supports)
        assert source.checked_at.date() <= date(2026, 12, 7)
    for place in selection.places:
        refs = list(place.fact_source_ids.values()) + [place.entry_price.source_ids]
        if place.opening_hours:
            refs.append(place.opening_hours.source_ids)
        assert all(sid in sources for group in refs for sid in group)
        assert place.fact_source_ids["name"]
        assert place.fact_source_ids["visit_duration_minutes"] == []
    assert SCHEMA_VERSION == "1.1-draft"


def test_coverage_distinguishes_partial_week_and_published_price(catalog):
    places = catalog.search().places
    hours = [p for p in places if p.opening_hours and any(p.opening_hours.weekly.values())]
    full_week = [p for p in hours if all(p.opening_hours.weekly.get(day) is not None
                for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"))]
    prices = [p for p in places if p.entry_price.kind == "published_price"]
    assert len(hours) == 15
    assert len(full_week) == 8
    assert len(prices) == 7
    assert len([p for p in prices if p.entry_price.amount_kzt == 0]) == 5
    assert len([p for p in hours if p.entry_price.kind == "published_price"]) == 3


def test_raw_fractional_price_is_not_rounded(catalog):
    place = index(catalog)["almaty-botanical-garden"]
    assert place.entry_price.amount_kzt is None and place.entry_price.kind == "unknown"
    assert "932,14" in place.entry_price.assumption
    selection = catalog.search(query="Ботанический")
    assert any("932,14" in f.value for s in selection.sources for f in s.supports)


@pytest.mark.parametrize("day,known,candidate", [
    ("2026-11-30", False, True), ("2026-12-01", True, True),
    ("2026-12-07", False, False), ("2026-12-14", False, True),
])
def test_botanical_known_closure_and_unknown_mondays(catalog, day, known, candidate):
    result = catalog.search(query="Ботанический", start_date=day, include_unknown_hours=False)
    assert bool(result.places) is known
    # Unknown hours retain a candidate; a confirmed closure excludes it.
    assert bool(catalog.search(query="Ботанический", start_date=day).places) is candidate


@pytest.mark.parametrize("day,known", [("2026-11-25", True), ("2026-11-26", False),
                                      ("2026-11-28", True)])
def test_apartment_only_agreed_weekdays(catalog, day, known):
    result = catalog.search(query="музей-квартира", start_date=day, include_unknown_hours=False)
    assert bool(result.places) is known


def test_midnight_and_twenty_four_hours_are_not_truncated(catalog):
    places = index(catalog)
    for key in ("almaty-central-park", "almaty-arbat", "almaty-independence-monument"):
        assert places[key].opening_hours is None
        assert places[key].entry_price.amount_kzt == 0
    assert places["almaty-observatorium"].opening_hours.weekly["thu"] is None
    assert places["almaty-ykhlas-museum"].opening_hours is None
    assert "23:59" not in json.dumps([p.model_dump(mode="json") for p in places.values()])


def test_known_conflicts_do_not_become_normalized_facts(catalog):
    places = index(catalog)
    for key in ("almaty-kasteev-museum", "almaty-ykhlas-museum", "almaty-city-museum",
                "almaty-kunayev-museum", "almaty-ascension-cathedral", "almaty-central-mosque"):
        assert places[key].coordinates is None
        assert places[key].fact_source_ids["coordinates"] == []
    for key in ("almaty-tlendiev-museum", "almaty-musrepov-museum", "almaty-observatorium"):
        assert places[key].address is None
        assert places[key].fact_source_ids["address"] == []


def test_science_museums_have_distinct_ids_and_no_invented_individual_tariff(catalog):
    places = index(catalog)
    for suffix in ("archaeology-museum", "rare-books-museum", "nature-museum"):
        place = places["almaty-" + suffix]
        assert place.address.endswith('«Ғылым ордасы»')
        assert place.entry_price.amount_kzt is None
        assert place.opening_hours.weekly["fri"] is None
        assert place.opening_hours.weekly["sat"][0].end_time == "17:00"
        assert place.opening_hours.weekly["sun"] == []
        assert len(place.opening_hours.weekly["thu"]) == 2


def test_transport_tariff_is_not_an_entry_price(catalog):
    place = index(catalog)["almaty-kok-tobe"]
    assert place.entry_price.kind == "unknown" and place.entry_price.amount_kzt is None
    assert place.opening_hours is None
    result = catalog.search(query="Кок-Тобе")
    assert any(f.field == "reported_transport_tariff" and "10000" in f.value
               for s in result.sources for f in s.supports)


def test_date_and_interest_search_returns_only_related_evidence(catalog):
    selection = catalog.search(interests=["nature"], start_date="2026-11-26",
                               include_unknown_hours=False)
    assert {p.place_id for p in selection.places} == {
        "almaty-botanical-garden", "almaty-nature-museum",
    }
    entities = ({p.place_id for p in selection.places} | {p.entry_price.basis_id for p in selection.places}
                | {b.basis_id for b in selection.cost_bases})
    assert all(f.entity_id in entities for s in selection.sources for f in s.supports)
    assert [p.place_id for p in catalog.search(interests=["food"]).places] == ["almaty-green-bazaar"]


def test_old_coordinate_evidence_date_not_silently_refreshed(catalog):
    sources = {s.source_id: s for s in catalog.search().sources}
    assert sources["central-wikipedia"].checked_at.date() == date(2026, 11, 16)
    assert all(s.checked_at.date() == date(2026, 11, 26)
               for sid, s in sources.items()
               if sid not in {"central-wikipedia", "zoo-tourism-age-20261204", "botanical-closed-20261207"}
               and not sid.startswith("cost-"))
    assert sources["botanical-closed-20261207"].checked_at.date() == date(2026, 12, 7)
    assert sources["zoo-tourism-age-20261204"].checked_at.date() == date(2026, 12, 4)
    assert all(s.checked_at.date() == date(2026, 11, 30)
               for sid, s in sources.items()
               if sid.startswith("cost-") and sid != "cost-tagam-altynsarin-wolt-20261204")
    assert sources["cost-tagam-altynsarin-wolt-20261204"].checked_at.date() == date(2026, 12, 4)


def test_closed_candidates_were_not_added(catalog):
    names = [p.name.casefold() for p in catalog.search().places]
    assert not any("муканов" in name or "первого президента" in name for name in names)


def test_expanded_cli_from_project_root():
    result = subprocess.run(
        [sys.executable, "-m", "src.catalog", "--interest", "food"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True,
        env=os.environ | {"PYTHONIOENCODING": "cp1252"},
    )
    data = json.loads(result.stdout.decode("utf-8"))
    assert [p["place_id"] for p in data["places"]] == ["almaty-green-bazaar"]
    assert data["sources"]
