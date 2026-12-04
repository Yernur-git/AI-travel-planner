"""Validate cost evidence independently of catalogue search and generation."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from src.contracts.models import CostBasis, Source

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
COMPONENT_FIELDS = {"reported_component_price", "reported_tariff"}


class CostRegistryError(ValueError):
    """The independent cost registry is unreadable or inconsistent."""


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CostRegistryError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _index(records, attribute):
    result = {}
    for record in records:
        key = getattr(record, attribute)
        if key in result:
            raise CostRegistryError(f"Duplicate {attribute}: {key}")
        result[key] = record
    return result


def load_cost_registry(
    data_dir: str | Path = DATA_DIR,
) -> tuple[tuple[CostBasis, ...], tuple[Source, ...]]:
    """Validate files and evidence links using the existing contract models.

    Sources support reported components of an estimate, not its derived total.
    This checks structure and references; meaning and applicability need review.
    """
    parsed = []
    for filename, model in (("cost-bases.json", CostBasis),
                            ("cost-basis-sources.json", Source)):
        try:
            raw = json.loads((Path(data_dir) / filename).read_text(encoding="utf-8-sig"),
                             object_pairs_hook=_unique_keys)
            parsed.append(TypeAdapter(list[model]).validate_python(raw))
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            raise CostRegistryError(f"Cannot load {filename}: {exc}") from exc
    bases, sources = parsed
    validate_cost_registry(bases, sources)
    return tuple(bases), tuple(sources)


def validate_cost_registry(bases, sources) -> None:
    """Check both file-loaded and trusted Python-supplied registry references."""
    basis_index = _index(bases, "basis_id")
    source_index = _index(sources, "source_id")
    used_sources = set()
    for basis in bases:
        if basis.category not in {"food", "transport"}:
            raise CostRegistryError("Only food and transport belong in this registry")
        if basis.assumption is None:
            raise CostRegistryError(f"Missing unit, method and limitations: {basis.basis_id}")
        if len(basis.source_ids) != len(set(basis.source_ids)):
            raise CostRegistryError(f"Duplicate source reference: {basis.basis_id}")
        if basis.kind != "unknown" and not basis.source_ids:
            raise CostRegistryError(f"Missing evidence: {basis.basis_id}")
        fields = {"amount_kzt"} if basis.kind == "published_price" else COMPONENT_FIELDS
        for sid in basis.source_ids:
            source = source_index.get(sid)
            if source is None or not any(
                fact.entity_id == basis.basis_id and fact.field in fields
                for fact in source.supports
            ):
                raise CostRegistryError(f"Unsupported source: {sid} -> {basis.basis_id}")
            used_sources.add(sid)
    for source in sources:
        if source.source_id not in used_sources:
            raise CostRegistryError(f"Unreferenced source: {source.source_id}")
        for fact in source.supports:
            basis = basis_index.get(fact.entity_id)
            if basis is None:
                raise CostRegistryError(f"Unknown supported entity: {fact.entity_id}")
            fields = {"amount_kzt"} if basis.kind == "published_price" else COMPONENT_FIELDS
            if fact.field not in fields or source.source_id not in basis.source_ids:
                raise CostRegistryError(f"Unsupported fact: {source.source_id} -> {fact.entity_id}")
