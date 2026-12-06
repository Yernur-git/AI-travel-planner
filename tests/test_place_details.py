"""Offline API and evidence-integrity checks; websites are checked manually."""

import json
from pathlib import Path

import pytest

from src.catalog import load_catalog
from src.catalog.details import CatalogVersionMismatch, PlaceDetailsError, get_place_details

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


@pytest.fixture
def registry_dir(tmp_path):
    for filename in ("places.json", "sources.json", "cost-bases.json",
                     "cost-basis-sources.json", "place-details.json"):
        (tmp_path / filename).write_bytes((DATA / filename).read_bytes())
    return tmp_path


def edit(root, change):
    path = root / "place-details.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    change(value)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def test_current_coverage_and_inherited_facts():
    selection = load_catalog().search()
    catalog_sources = {s.source_id: s.model_dump(mode="json") for s in selection.sources}
    details = get_place_details(p.place_id for p in selection.places)
    assert len(details) == 25
    counts = {field: sum(bool(d[field]) for d in details.values()) for field in
              ("description", "highlights", "address", "coordinates", "photo",
               "official_website", "social_links", "reviews")}
    assert counts == dict(description=25, highlights=25, address=21, coordinates=8,
                          photo=2, official_website=17, social_links=3, reviews=1)
    for place in selection.places:
        value = details[place.place_id]
        assert value["name"] == place.name
        assert value["address"] == place.address
        assert value["coordinates"] == (place.coordinates.model_dump() if place.coordinates else None)
        assert value["catalog_version"] == selection.catalog_version
        for field in ("name", "address", "coordinates"):
            assert value["field_source_ids"][field] == place.fact_source_ids.get(field, [])
        assert not {"entry_price", "opening_hours", "amount_kzt", "budget"} & value.keys()
        sources = {s["source_id"]: s for s in value["sources"]}
        for source_id in sources.keys() & catalog_sources.keys():
            assert sources[source_id] == catalog_sources[source_id]
        for refs in value["field_source_ids"].values():
            assert set(refs) <= sources.keys()
    json.dumps(details, ensure_ascii=False)


def test_missing_ids_null_fields_duplicates_and_empty_input():
    pid = "almaty-tlendiev-museum"
    details = get_place_details([pid, "unknown-place", pid])
    assert list(details) == [pid, "unknown-place"]
    assert details["unknown-place"] is None
    assert details[pid]["description"]
    assert details[pid]["address"] is None
    assert details[pid]["coordinates"] is None
    assert details[pid]["photo"] is None
    assert details[pid]["reviews"] == []
    assert get_place_details([]) == {}


@pytest.mark.parametrize("value", ["almaty-arbat", b"id", None, [None], [1], [True], [""], [" "]])
def test_input_errors(value):
    with pytest.raises(TypeError):
        get_place_details(value)


def test_default_path_and_independent_return_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pid = "almaty-central-museum"
    value = get_place_details([pid])[pid]
    value["highlights"].clear()
    value["photo"]["author"] = "changed"
    value["sources"][0]["title"] = "changed"
    fresh = get_place_details([pid])[pid]
    assert fresh["highlights"]
    assert fresh["photo"]["author"] == "Davide Mauro"
    assert all(s["title"] != "changed" for s in fresh["sources"])


@pytest.mark.parametrize("payload", [b"\xff", b"{", b"{}", b"[]",
                                     b'{"schema_version":"1","schema_version":"1"}'])
def test_unreadable_registry_is_error_even_for_absent_ids(registry_dir, payload):
    (registry_dir / "place-details.json").write_bytes(payload)
    with pytest.raises(PlaceDetailsError):
        get_place_details(["unknown"], data_dir=registry_dir)


def test_missing_registry_and_broken_catalogue_are_errors(registry_dir):
    (registry_dir / "place-details.json").unlink()
    with pytest.raises(PlaceDetailsError, match="place-details.json"):
        get_place_details([], data_dir=registry_dir)
    (registry_dir / "place-details.json").write_bytes((DATA / "place-details.json").read_bytes())
    (registry_dir / "places.json").write_text("[]", encoding="utf-8")
    with pytest.raises(PlaceDetailsError):
        get_place_details(["unknown"], data_dir=registry_dir)


@pytest.mark.parametrize("change", [
    lambda r: r["places"].append(r["places"][0]),
    lambda r: r["sources"].append(r["sources"][0]),
    lambda r: r["places"][0].update(place_id="unknown"),
    lambda r: r["places"][0].update(address="a conflicting copy"),
    lambda r: r["places"][0].update(entry_price=0),
    lambda r: r["places"][0].pop("photo"),
    lambda r: r["places"][0].update(description=" "),
    lambda r: r["places"][0]["field_source_ids"].update(description=[]),
    lambda r: r["places"][0]["field_source_ids"].update(description=["missing"]),
    lambda r: r["places"][0]["field_source_ids"].update(description=["details-botanical-garden"]),
    lambda r: r["places"][0]["field_source_ids"].update(photo=["details-kasteev-museum"]),
    lambda r: r["sources"][0].update(checked_at="2026-12-07T12:00:00"),
    lambda r: r["sources"][0].update(checked_at="not-a-date"),
    lambda r: r["sources"][0].update(url="javascript:alert(1)"),
    lambda r: r["sources"][0].update(source_id="kasteev-tourism"),
    lambda r: r["sources"][0]["supports"][0].update(place_id="unknown"),
    lambda r: r["sources"][0]["supports"][0].update(fields=["reviews"]),
    lambda r: r["places"][1]["official_website"].update(source_ids=["details-zoo"]),
    lambda r: r["places"][4]["photo"].pop("license_url"),
    lambda r: r["places"][13]["reviews"][0].update(published_on="2026-13-12"),
])
def test_registry_inconsistencies_fail_as_errors(registry_dir, change):
    edit(registry_dir, change)
    with pytest.raises(PlaceDetailsError):
        get_place_details(["almaty-arbat"], data_dir=registry_dir)


def test_known_place_without_entry_is_absent(registry_dir):
    pid = "almaty-kasteev-museum"

    def remove(registry):
        registry["places"] = [p for p in registry["places"] if p["place_id"] != pid]
        registry["sources"] = [s for s in registry["sources"]
                               if not any(f["place_id"] == pid for f in s["supports"])]

    edit(registry_dir, remove)
    assert get_place_details([pid], data_dir=registry_dir) == {pid: None}


def test_versions_guard_old_results_and_do_not_affect_planner_catalogue(registry_dir):
    before = load_catalog(registry_dir).search()
    pid = before.places[0].place_id
    first = get_place_details([pid], data_dir=registry_dir,
                              expected_catalog_version=before.catalog_version)[pid]
    # Whitespace changes alone identify a distinct presentation snapshot.
    path = registry_dir / "place-details.json"
    path.write_bytes(path.read_bytes() + b"\n")
    second = get_place_details([pid], data_dir=registry_dir)[pid]
    assert first["details_version"] != second["details_version"]
    after = load_catalog(registry_dir).search()
    assert after == before
    with pytest.raises(CatalogVersionMismatch):
        get_place_details([pid], data_dir=registry_dir, expected_catalog_version="sha256:old")


def test_nullable_description_is_different_from_corruption(registry_dir):
    def remove_description(registry):
        entry = registry["places"][0]
        entry["description"] = None
        entry["field_source_ids"].pop("description")
    edit(registry_dir, remove_description)
    value = get_place_details(["almaty-kasteev-museum"], data_dir=registry_dir)
    assert value["almaty-kasteev-museum"]["description"] is None
    assert value["almaty-kasteev-museum"]["highlights"]
