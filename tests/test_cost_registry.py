"""Offline integrity checks; no claim that pytest verifies website prices."""

import json
from pathlib import Path

import pytest

from src.catalog import load_catalog
from src.catalog.cost_registry import CostRegistryError, load_cost_registry

ROOT = Path(__file__).resolve().parents[1]
FILES = ("cost-bases.json", "cost-basis-sources.json")


@pytest.fixture
def registry_dir(tmp_path):
    for filename in FILES:
        (tmp_path / filename).write_bytes((ROOT / "data" / filename).read_bytes())
    return tmp_path


def edit(root, filename, change):
    path = root / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_real_snapshot_preserves_unknown_food_and_editorial_transport():
    bases, sources = load_cost_registry()
    food = next(b for b in bases if b.basis_id == "almaty-food-meal-reserve-v1")
    transport = next(b for b in bases if b.basis_id == "almaty-local-bus-transfer-reserve-v1")
    assert food.category == "food" and food.kind == "unknown" and food.amount_kzt is None
    assert transport.category == "transport" and transport.kind == "editorial_estimate"
    assert transport.amount_kzt == 2 * 120
    assert all(b.assumption and b.source_ids for b in bases)
    assert len(sources) == 8
    assert all(s.checked_at.isoformat() == "2026-11-30T22:25:43+05:00"
               for s in sources if s.source_id.startswith("cost-") and s.source_id != "cost-tagam-altynsarin-wolt-20261204")
    assert next(s for s in sources if s.source_id == "cost-tagam-altynsarin-wolt-20261204").checked_at.isoformat() == "2026-12-04T16:22:29+05:00"
    assert all(s.published_at is None and s.valid_until is None for s in sources)
    assert all(f.field != "amount_kzt" for s in sources for f in s.supports)


def test_registry_ids_do_not_collide_with_place_catalogue():
    bases, sources = load_cost_registry()
    selection = load_catalog().search()
    existing = {p.place_id for p in selection.places} | {p.entry_price.basis_id for p in selection.places}
    assert not existing.intersection(b.basis_id for b in bases)
    place_sources = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    assert not {s["source_id"] for s in place_sources}.intersection(s.source_id for s in sources)


def test_default_path_and_fresh_objects(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bases, sources = load_cost_registry()
    bases[0].source_ids.clear()
    sources[0].supports.clear()
    fresh_bases, fresh_sources = load_cost_registry()
    assert fresh_bases[0].source_ids and fresh_sources[0].supports


@pytest.mark.parametrize("filename", FILES)
def test_missing_or_invalid_file_fails(registry_dir, filename):
    path = registry_dir / filename
    path.unlink()
    with pytest.raises(CostRegistryError, match=filename):
        load_cost_registry(registry_dir)
    path.write_bytes(b"\xff")
    with pytest.raises(CostRegistryError, match=filename):
        load_cost_registry(registry_dir)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(CostRegistryError):
        load_cost_registry(registry_dir)


@pytest.mark.parametrize("filename", FILES)
def test_duplicate_json_keys_rejected(registry_dir, filename):
    (registry_dir / filename).write_text('[{"kind":"unknown","kind":"published_price"}]', encoding="utf-8")
    with pytest.raises(CostRegistryError, match="Duplicate JSON key"):
        load_cost_registry(registry_dir)


@pytest.mark.parametrize("amount", [120.5, "240", True, -1, None])
def test_invalid_known_money_is_not_rounded_or_coerced(registry_dir, amount):
    edit(registry_dir, FILES[0], lambda data: data[1].update(amount_kzt=amount))
    with pytest.raises(CostRegistryError):
        load_cost_registry(registry_dir)


@pytest.mark.parametrize("filename", FILES)
def test_duplicate_record_ids_rejected(registry_dir, filename):
    edit(registry_dir, filename, lambda data: data.append(data[0]))
    with pytest.raises(CostRegistryError, match="Duplicate"):
        load_cost_registry(registry_dir)


@pytest.mark.parametrize("change", [
    lambda data: data[0].update(category="entry"),
    lambda data: data[0].update(amount_kzt=0),
    lambda data: data[1].update(assumption=None),
    lambda data: data[1].update(assumption=" "),
    lambda data: data[1].update(source_ids=[]),
    lambda data: data[1].update(source_ids=["absent"]),
    lambda data: data[1]["source_ids"].append(data[1]["source_ids"][0]),
    lambda data: data[1].update(kind="published_price"),
])
def test_invalid_basis_or_evidence_rejected(registry_dir, change):
    edit(registry_dir, FILES[0], change)
    with pytest.raises(CostRegistryError):
        load_cost_registry(registry_dir)


@pytest.mark.parametrize("change", [
    lambda data: data.pop(),
    lambda data: data[0]["supports"][0].update(entity_id="absent"),
    lambda data: data[0]["supports"][0].update(field="amount_kzt"),
    lambda data: data[0]["supports"][0].update(field="unrelated"),
    lambda data: data[0].update(checked_at="2026-11-30T22:25:43"),
    lambda data: data[0].update(url="not a URL"),
    lambda data: data.append(dict(data[0], source_id="orphan")),
])
def test_invalid_source_rejected(registry_dir, change):
    edit(registry_dir, FILES[1], change)
    with pytest.raises(CostRegistryError):
        load_cost_registry(registry_dir)


def test_unknown_without_component_evidence_and_zero_published_price_are_distinct(registry_dir):
    edit(registry_dir, FILES[0], lambda data: data[0].update(source_ids=[]))
    edit(registry_dir, FILES[1], lambda data: data.__setitem__(slice(None), [
        source for source in data
        if not any(fact["entity_id"] == "almaty-food-meal-reserve-v1" for fact in source["supports"])
    ]))
    bases, _ = load_cost_registry(registry_dir)
    assert bases[0].amount_kzt is None
    # Synthetic boundary case, not a real free transport offer.
    edit(registry_dir, FILES[0], lambda data: data[1].update(kind="published_price", amount_kzt=0))
    edit(registry_dir, FILES[1], lambda data: data[0]["supports"][0].update(field="amount_kzt", value="Synthetic free service"))
    bases, _ = load_cost_registry(registry_dir)
    assert bases[1].amount_kzt == 0 and bases[1].kind == "published_price"
