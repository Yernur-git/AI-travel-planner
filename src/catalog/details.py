"""Offline presentation evidence, independent of planning and money models."""

from collections.abc import Iterable
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

from .catalog import DATA_DIR, CatalogError, _no_duplicate_keys, load_catalog

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
DetailField = Literal["description", "highlights", "official_website", "social_links",
                      "reviews", "photo", "notes"]


class PlaceDetailsError(ValueError):
    """The registry or its catalogue dependency is unreadable/inconsistent."""


class CatalogVersionMismatch(PlaceDetailsError):
    """Presentation enrichment was requested for a different catalogue snapshot."""


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Support(_Record):
    place_id: Text
    fields: list[DetailField] = Field(min_length=1)
    evidence: Text


class _Source(_Record):
    source_id: Text
    url: HttpUrl
    title: Text
    publisher: Text
    checked_at: Text
    supports: list[_Support] = Field(min_length=1)


class _Link(_Record):
    url: HttpUrl
    source_ids: list[Text] = Field(min_length=1)


class _Social(_Link):
    platform: Text
    ownership_evidence: Text
    access_note: Text


class _Review(_Link):
    title: Text
    author: Text
    published_on: Text
    kind: Literal["article", "video"]
    summary: Text
    content_checked: Text


class _Photo(_Link):
    page_url: HttpUrl
    author: Text
    author_url: HttpUrl
    license: Text
    license_url: HttpUrl
    attribution: Text
    alt: Text
    taken_on: Text
    changes: Text
    usage_requirements: Text


class _Entry(_Record):
    place_id: Text
    description: Text | None
    highlights: list[Text]
    official_website: _Link | None
    social_links: list[_Social]
    reviews: list[_Review]
    photo: _Photo | None
    notes: list[Text]
    field_source_ids: dict[DetailField, list[Text]]


class _Registry(_Record):
    schema_version: Literal["1"]
    sources: list[_Source]
    places: list[_Entry]


def _index(items, attribute):
    result = {}
    for item in items:
        key = getattr(item, attribute)
        if key in result:
            raise PlaceDetailsError(f"Duplicate {attribute}: {key}")
        result[key] = item
    return result


def _validate(registry, places, catalog_sources):
    entries = _index(registry.places, "place_id")
    sources = _index(registry.sources, "source_id")
    if sources.keys() & catalog_sources.keys():
        raise PlaceDetailsError("Details source IDs collide with catalogue")
    for source in sources.values():
        checked = datetime.fromisoformat(source.checked_at)
        if checked.tzinfo is None or checked.utcoffset() is None:
            raise PlaceDetailsError(f"Timezone required: {source.source_id}")
        for support in source.supports:
            if support.place_id not in entries:
                raise PlaceDetailsError(f"Unknown support place: {support.place_id}")
            if len(support.fields) != len(set(support.fields)):
                raise PlaceDetailsError("Duplicate supported field")
    for entry in entries.values():
        if entry.place_id not in places:
            raise PlaceDetailsError(f"Unknown registry place: {entry.place_id}")

        def check(ids, field):
            if not ids or len(ids) != len(set(ids)):
                raise PlaceDetailsError(f"Missing/duplicate evidence: {entry.place_id}.{field}")
            for source_id in ids:
                source = sources.get(source_id)
                if source is None or not any(s.place_id == entry.place_id and field in s.fields
                                             for s in source.supports):
                    raise PlaceDetailsError(f"Unsupported evidence: {entry.place_id}.{field}: {source_id}")

        for field in ("description", "highlights", "official_website", "social_links",
                      "reviews", "photo", "notes"):
            value = getattr(entry, field)
            ids = entry.field_source_ids.get(field, [])
            if value:
                check(ids, field)
            elif ids:
                raise PlaceDetailsError(f"Absent field claims evidence: {entry.place_id}.{field}")
        for field, items in (("official_website", [entry.official_website] if entry.official_website else []),
                             ("social_links", entry.social_links), ("reviews", entry.reviews),
                             ("photo", [entry.photo] if entry.photo else [])):
            for item in items:
                check(item.source_ids, field)
                if not set(item.source_ids) <= set(entry.field_source_ids[field]):
                    raise PlaceDetailsError(f"Unlisted item evidence: {field}")
        for review in entry.reviews:
            date.fromisoformat(review.published_on)
        if entry.photo:
            date.fromisoformat(entry.photo.taken_on)
    return entries, sources


def get_place_details(
    place_ids: Iterable[str], *, data_dir: str | Path = DATA_DIR,
    expected_catalog_version: str | None = None,
) -> dict[str, dict | None]:
    """Return independent JSON-compatible dictionaries, or None for absent IDs.

    Reads the whole registry on every call; corruption raises PlaceDetailsError,
    including for unknown IDs. Does not fetch URLs or call an AI provider.
    """
    if isinstance(place_ids, (str, bytes)):
        raise TypeError("place_ids must be an iterable of strings, not a string")
    ids = list(place_ids)
    if any(not isinstance(value, str) or not value.strip() for value in ids):
        raise TypeError("Each place_id must be a nonempty string")
    path = Path(data_dir) / "place-details.json"
    try:
        payload = path.read_bytes()
        registry = _Registry.model_validate(json.loads(payload.decode("utf-8-sig"),
                                                       object_pairs_hook=_no_duplicate_keys))
        selection = load_catalog(data_dir).search()
        places = {p.place_id: p for p in selection.places}
        catalog_sources = {s.source_id: s for s in selection.sources}
        entries, sources = _validate(registry, places, catalog_sources)
    except (OSError, UnicodeError, ValueError, CatalogError) as exc:
        raise PlaceDetailsError(f"Cannot load place-details.json/catalogue: {exc}") from exc
    if expected_catalog_version is not None and expected_catalog_version != selection.catalog_version:
        raise CatalogVersionMismatch("Requested catalogue version differs from current catalogue")
    version = "sha256:" + hashlib.sha256(payload).hexdigest()
    result = {}
    for place_id in ids:
        entry = entries.get(place_id)
        if entry is None:
            result[place_id] = None
            continue
        place = places[place_id]
        value = entry.model_dump(mode="json")
        value.update(name=place.name, address=place.address,
                     coordinates=place.coordinates.model_dump(mode="json") if place.coordinates else None,
                     catalog_version=selection.catalog_version, details_version=version)
        for field in ("name", "address", "coordinates"):
            value["field_source_ids"][field] = list(place.fact_source_ids.get(field, []))
        used = {sid for refs in value["field_source_ids"].values() for sid in refs}
        value["sources"] = [(sources[sid] if sid in sources else catalog_sources[sid]).model_dump(mode="json")
                            for sid in sorted(used)]
        result[place_id] = value
    return result
