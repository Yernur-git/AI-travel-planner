"""Offline RoutingResult fixtures for UI tests and local screenshots.

No Gemini and no ORS calls. Road numbers come only from the saved ORS evidence
in docs/routing-evidence for the original catalogue pair Парк Панфиловцев →
Зелёный базар. The separate research road points from the driving follow-up are
never used as object coordinates. The planner draft is synthetic.
"""
from datetime import date, datetime
import json
from pathlib import Path

from src.ai.gemini import Settings
from src.catalog import load_catalog
from src.contracts.models import SCHEMA_VERSION, TripRequest
from src.routing import (RoutingError, RoutingRequest, RoutingResult, RoutingSession,
                         RoutingSettings, plan_trip_with_routing)

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "routing-evidence"
PARK = "almaty-panfilov-park"
BAZAAR = "almaty-green-bazaar"
# Places without catalogue coordinates: routing must stay unknown with zero I/O.
DAY2_PLACES = ("almaty-kasteev-museum", "almaty-arbat")
START = date(2026, 12, 19)


class UnplannedIO(BaseException):
    """BaseException so RoutingSession cannot swallow it as API_ERROR."""


def _load(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


def saved_ors_replay():
    """Transport replaying saved ORS answers; any other request aborts the test."""
    smoke = _load("20261212T174854Z-smoke.json")
    followup = _load("20261212-driving-followup.json")
    pair = tuple(tuple(point) for point in smoke["coordinates_lon_lat"])
    routed = {row["profile"]: row for row in smoke["rows"] if row["status"] == "routed"}
    car = followup["attempts"][0]
    assert car["point_scope"] == "original_catalog_object_coordinates"
    assert [p["place_id"] for p in car["points"]] == [PARK, BAZAAR]
    calls = []

    def transport(settings, profile, coordinates):
        calls.append((profile, coordinates))
        if tuple(coordinates) != pair:
            raise UnplannedIO(f"unplanned routing pair {coordinates}")
        if profile in routed:
            row = routed[profile]
            return {"routes": [{"summary": {"distance": row["distance_m"],
                                            "duration": row["duration_seconds"]}}]}
        if profile == "driving-car":
            raise RoutingError(car["unknown_reason"], http_status=car["http_status"],
                               provider_error_code=car["provider_error_code"])
        raise UnplannedIO(f"unplanned profile {profile}")

    checked = {row["profile"]: datetime.fromisoformat(row["checked_at"]) for row in routed.values()}
    return transport, calls, checked


def trip_request(days=2):
    return TripRequest(
        schema_version=SCHEMA_VERSION, start_date=START,
        end_date=date.fromordinal(START.toordinal() + days - 1), budget_kzt=30000,
        interests=["culture", "walking"], city="Almaty", currency="KZT", travelers=1,
        language="ru",
    )


def _draft(catalog, request):
    selection = catalog.search()
    places = {p.place_id: p for p in selection.places}
    food = next(b for b in selection.cost_bases if b.category == "food")

    def visit(aid, pid, start, end):
        place = places[pid]
        return dict(activity_id=aid, kind="visit", place_id=pid, start_time=start, end_time=end,
                    reason="Синтетический черновик для offline-проверки UI.",
                    source_ids=place.fact_source_ids["name"],
                    cost_basis_ids=[place.entry_price.basis_id])

    def meal(aid, start, end):
        return dict(activity_id=aid, kind="meal", place_id=None, start_time=start, end_time=end,
                    reason="Синтетический обед для offline-проверки UI.", source_ids=[],
                    cost_basis_ids=[food.basis_id])

    plan = [[visit("d1-park", PARK, "10:00", "11:00"), meal("d1-lunch", "11:00", "11:40"),
             visit("d1-bazaar", BAZAAR, "12:00", "13:00")],
            [visit("d2-museum", DAY2_PLACES[0], "10:00", "11:30"), meal("d2-lunch", "11:45", "12:25"),
             visit("d2-arbat", DAY2_PLACES[1], "12:45", "13:45")]]
    days = []
    for offset, activities in enumerate(plan[:(request.end_date - request.start_date).days + 1]):
        days.append(dict(
            date=date.fromordinal(request.start_date.toordinal() + offset).isoformat(),
            activities=activities,
            transfers=[dict(from_activity_id=l["activity_id"], to_activity_id=r["activity_id"],
                            duration_minutes=None, method="unknown", cost_basis_ids=[])
                       for l, r in zip(activities, activities[1:])],
        ))
    return dict(days=days, assumptions=[])


def plan_offline(routing_request, *, routing_transport=None, api_key="offline-fixture"):
    """Run the real routing backend offline for one RoutingRequest.

    Gemini is replaced by a synthetic draft; ORS by the saved-evidence replay
    (or an explicit synthetic transport). Returns result, session, ORS calls and
    the number of fake Gemini calls.
    """
    catalog = load_catalog()
    draft = json.dumps(_draft(catalog, routing_request.trip))
    gemini_calls = []

    def gemini(settings, prompt, schema):
        gemini_calls.append(1)
        return draft

    if routing_transport is None:
        transport, calls, checked = saved_ors_replay()
    else:
        calls, checked = [], {}

        def transport(settings, profile, coordinates):
            calls.append((profile, coordinates))
            return routing_transport(settings, profile, coordinates)
    session = RoutingSession(RoutingSettings(api_key), transport=transport)
    result = plan_trip_with_routing(
        routing_request, routing_session=session, catalog=catalog,
        settings=Settings("offline-fixture"), transport=gemini,
    )
    payload = result.model_dump(mode="json")
    # Keep the real ORS check time from the saved evidence instead of "now".
    for leg in payload["legs"]:
        if leg["checked_at"] is not None and leg["profile"] in checked:
            leg["checked_at"] = checked[leg["profile"]].isoformat()
    return RoutingResult.model_validate(payload), session, calls, len(gemini_calls)


def build_routing_result(mode="walking", *, days=2, routing_transport=None, api_key="offline-fixture"):
    request = RoutingRequest(schema_version="routing-v1", trip=trip_request(days), travel_mode=mode)
    return plan_offline(request, routing_transport=routing_transport, api_key=api_key)


def synthetic_error_transport(code, *, http_status=None, provider_error_code=None):
    """Synthetic failure for UI tests; never a real provider answer."""
    def transport(settings, profile, coordinates):
        raise RoutingError(code, http_status=http_status, provider_error_code=provider_error_code)
    return transport


if __name__ == "__main__":  # write offline JSON for manual screenshots
    out = ROOT / "output" / "routing-ui"
    out.mkdir(parents=True, exist_ok=True)
    for mode in ("walking", "cycling", "car", "taxi"):
        result, session, calls, gemini = build_routing_result(mode)
        (out / f"{mode}.json").write_text(result.model_dump_json(indent=1), encoding="utf-8")
        print(mode, result.result.status, "routing_requests", result.routing_requests,
              "http", len(calls), "gemini(fake)", gemini)
