"""Budget usefulness and provenance regressions; network providers are synthetic."""
from decimal import Decimal
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from src.ai.gemini import Settings, PlannerError, validate_draft
from src.budget import calculate_budget
from src.catalog import load_catalog
from src.contracts.models import CostBasis, PlanDraft, TripRequest, TripResult, Transfer
from src.routing import RoutingRequest, RoutingResult, plan_trip_with_routing
from src.routing.provider import RoutingSession, RoutingSettings
from src.ui.results import _money


def request(**patch):
    return TripRequest.model_validate(dict(schema_version="1.1-draft", start_date="2026-12-16",
        end_date="2026-12-16", budget_kzt=10000, interests=["history"], city="Almaty",
        currency="KZT", travelers=1, language="ru", visitor_category="adult_kz") | patch)


def selection(req):
    return load_catalog().search(interests=req.interests, start_date=req.start_date,
        end_date=req.end_date, visitor_category=req.visitor_category, include_meals=True)


def draft(req, sel, *, visit="almaty-central-museum", venue="almaty-qaganat-dostyk"):
    places = {p.place_id: p for p in sel.places}
    activities = [dict(activity_id="museum", kind="visit", place_id=visit,
        start_time="10:00", end_time="11:30", reason="Synthetic provider draft",
        source_ids=places[visit].fact_source_ids["name"], cost_basis_ids=[places[visit].entry_price.basis_id]),
        dict(activity_id="lunch", kind="meal", place_id=venue, start_time="12:15", end_time="13:00",
        reason="Synthetic provider draft", source_ids=[], cost_basis_ids=[places[venue].meal_basis_id])]
    return PlanDraft.model_validate(dict(days=[dict(date=req.start_date, activities=activities,
        transfers=[dict(from_activity_id="museum", to_activity_id="lunch", duration_minutes=None,
                        method="unknown", cost_basis_ids=[])])], assumptions=[]))


def bases(sel):
    return [p.entry_price for p in sel.places] + list(sel.cost_bases)


@pytest.mark.parametrize("value", [932.14, True, "932", "932,14", "932.140", Decimal("NaN"),
                                   Decimal("Infinity"), Decimal("932.141"), "-0.01"])
def test_money_rejects_float_ambiguous_input_and_sub_tiyin(value):
    with pytest.raises((ValidationError, ValueError)):
        CostBasis(basis_id="test", category="entry", amount_kzt=value, kind="editorial_estimate",
                  source_ids=[], assumption="Synthetic fixture")


@pytest.mark.parametrize("value", [0, 932, "932.14", Decimal("932.14"), Decimal("1E+3"), Decimal("932.0")])
def test_exact_money_roundtrip(value):
    b = CostBasis(basis_id="test", category="entry", amount_kzt=value,
                  kind="editorial_estimate", source_ids=[], assumption="Synthetic fixture")
    assert CostBasis.model_validate_json(b.model_dump_json()) == b
    assert not isinstance(b.amount_kzt, float)


def test_tiyin_arithmetic_boundary_and_signed_remaining():
    req = request(budget_kzt=1000, interests=["nature"])
    sel = selection(req)
    plan = draft(req, sel, visit="almaty-botanical-garden")
    price = next(p.entry_price for p in sel.places if p.place_id == "almaty-botanical-garden")
    assert price.amount_kzt == Decimal("932.14")
    meal = next(b for b in sel.cost_bases if b.basis_id == plan.days[0].activities[1].cost_basis_ids[0])
    # Synthetic food amount isolates exact addition and the budget boundary.
    for food, total, status, remainder in [("67.86", 1000, "within_budget", 0),
                                         ("67.87", Decimal("1000.01"), "over_budget", Decimal("-0.01"))]:
        supplied = [b if b.basis_id != meal.basis_id else b.model_copy(update={"amount_kzt": Decimal(food)})
                    for b in bases(sel)]
        budget = calculate_budget(req, plan, supplied, travel_mode="walking")
        assert (budget.total_estimate_kzt, budget.budget_status, budget.remaining_kzt) == (total, status, remainder)
        assert type(budget).model_validate_json(budget.model_dump_json()) == budget
    assert _money(Decimal("932.14")) == "932,14"


@pytest.mark.parametrize("category,expected", [(None,None), ("adult_kz",1500), ("adult_foreign",5000),
                                              ("student_kz",700), ("pupil_kz",300), ("pensioner_kz",700)])
def test_published_ticket_selection_is_explicit_and_has_evidence(category, expected):
    sel = selection(request(visitor_category=category))
    price = next(p.entry_price for p in sel.places if p.place_id == "almaty-central-museum")
    assert price.amount_kzt == expected
    if expected is not None:
        assert price.kind == "published_price" and price.assumption
        assert any(f.entity_id == price.basis_id and f.field == "amount_kzt"
                   for s in sel.sources if s.source_id in price.source_ids for f in s.supports)
    # Selection never overwrites the unprofiled catalogue record.
    original = next(p for p in load_catalog().search().places if p.place_id == "almaty-central-museum")
    assert original.entry_price.amount_kzt is None


def test_unknown_foreign_botanical_and_pupil_zoo_are_not_universal_adult_prices():
    sel = selection(request(interests=["nature"], visitor_category="adult_foreign"))
    assert next(p for p in sel.places if p.place_id == "almaty-botanical-garden").entry_price.amount_kzt is None
    sel = selection(request(interests=["nature"], visitor_category="pupil_kz"))
    assert next(p for p in sel.places if p.place_id == "almaty-zoo").entry_price.amount_kzt is None


def test_three_food_sets_are_scoped_estimates_from_delivery_menus():
    sel = selection(request())
    venues = [p for p in sel.places if p.meal_basis_id]
    assert len(venues) == 3
    expected = {"almaty-qaganat-dostyk":1680+980, "almaty-tagam-panfilov":1750+550,
                "almaty-tagam-kaldayakov":1750+550}
    for venue in venues:
        b = next(b for b in sel.cost_bases if b.basis_id == venue.meal_basis_id)
        assert venue.address and venue.coordinates and venue.opening_hours
        assert b.venue_id == venue.place_id and b.kind == "editorial_estimate"
        assert b.amount_kzt == expected[venue.place_id]
        assert "НЕ опубликованная цена в зале" in b.assumption
        assert all(any(f.entity_id == b.basis_id and f.field == "reported_component_price" for f in s.supports)
                   for s in sel.sources if s.source_id in b.source_ids)


def test_food_cannot_be_used_without_venue_or_from_another_branch():
    req = request(); sel = selection(req); plan = draft(req, sel)
    plan.days[0].activities[1].place_id = "almaty-tagam-panfilov"
    with pytest.raises(PlannerError) as e:
        validate_draft(plan.model_dump_json(), req, sel, defer_schedule=True)
    assert e.value.diagnostics[0]["code"] in {"MEAL_TOO_FAR", "MEAL_VENUE_BASIS_MISMATCH"}
    budget = calculate_budget(req, plan, bases(sel), travel_mode="walking")
    assert next(i for i in budget.items if i.category == "food").amount_kzt is None
    assert any(i.code == "COST_VENUE_MISMATCH" for i in budget.issues)
    plan.days[0].activities[1].place_id = None
    assert calculate_budget(req, plan, bases(sel)).total_estimate_kzt is None


def test_far_food_and_unspecified_meal_get_correction_instead_of_known_price():
    req = request(); sel = selection(req); plan = draft(req, sel, venue="almaty-tagam-kaldayakov")
    with pytest.raises(PlannerError) as e:
        validate_draft(plan.model_dump_json(), req, sel, defer_schedule=True)
    assert e.value.diagnostics[0]["code"] == "MEAL_TOO_FAR"
    plan.days[0].activities[1].place_id = None
    plan.days[0].activities[1].cost_basis_ids = []
    with pytest.raises(PlannerError) as e:
        validate_draft(plan.model_dump_json(), req, sel, defer_schedule=True)
    assert e.value.diagnostics[0]["code"] == "MEAL_LOCATION_REQUIRED"


@pytest.mark.parametrize("mode,unknown", [("walking",False),("cycling",True),("car",True),("taxi",True)])
def test_only_walking_without_paid_services_is_zero(mode, unknown):
    req = request(); sel = selection(req)
    budget = calculate_budget(req, draft(req, sel), bases(sel), travel_mode=mode)
    transport = next(i for i in budget.items if i.category == "transport")
    assert (transport.amount_kzt is None) is unknown
    if not unknown:
        assert transport.amount_kzt == 0 and transport.assumption and transport.kind == "editorial_estimate"
    assert (budget.total_estimate_kzt is None) is unknown


def test_missing_walking_transfer_still_requires_schedule_record():
    req = request(); sel = selection(req); plan = draft(req, sel)
    plan.days[0].transfers = []
    budget = calculate_budget(req, plan, bases(sel), travel_mode="walking")
    assert budget.total_estimate_kzt is None
    assert any(i.code == "MISSING_TRANSFER" for i in budget.issues)


def offline_result():
    req = request(); sel = selection(req); calls=[]
    def provider(*args):
        calls.append(1)
        return draft(req,sel).model_dump_json()
    session = RoutingSession(RoutingSettings("synthetic"), transport=lambda *a:
        {"routes":[{"summary":{"distance":1100,"duration":660}}]})
    result = plan_trip_with_routing(RoutingRequest(schema_version="routing-v1", trip=req, travel_mode="walking"),
        settings=Settings("synthetic"), transport=provider, routing_session=session)
    assert len(calls) == 1
    return result


def test_located_meal_is_routed_and_all_budget_items_are_accounted_for():
    envelope = offline_result(); result = envelope.result
    assert result.status == "ok" and result.schedule_check.status == "valid"
    assert envelope.routing_requests == 1
    leg = envelope.legs[0]
    assert leg.to_place_id == "almaty-qaganat-dostyk" and not leg.via_activity_ids
    assert leg.duration_minutes == 11 and leg.buffer_minutes == 5 and leg.required_minutes == 16
    assert leg.ready_at < leg.departure_at.replace(hour=12,minute=15)
    assert result.budget.total_estimate_kzt == 1500 + 2660
    assert sum(i.amount_kzt for i in result.budget.items) == result.itinerary[0].total_estimate_kzt == 4160
    assert result.itinerary[0].activities[1].address and result.itinerary[0].activities[1].coordinates
    assert RoutingResult.model_validate_json(envelope.model_dump_json()) == envelope


def test_meal_road_violation_is_repaired_with_same_ors_cache():
    req=request(); sel=selection(req); calls=[]
    def provider(settings,prompt,schema):
        plan=draft(req,sel); calls.append(prompt)
        if len(calls)==1:
            plan.days[0].activities[1].start_time="11:30"
        return plan.model_dump_json()
    session=RoutingSession(RoutingSettings("synthetic"),transport=lambda *a:
        {"routes":[{"summary":{"distance":1100,"duration":660}}]})
    result=plan_trip_with_routing(RoutingRequest(schema_version="routing-v1",trip=req,travel_mode="walking"),
        settings=Settings("synthetic"),transport=provider,routing_session=session)
    assert result.result.status=="ok" and result.result.metadata.attempts==len(calls)==2
    assert "INSUFFICIENT_TRANSFER_TIME" in calls[1]
    assert result.routing_requests==1


def test_zero_walking_cost_does_not_hide_unknown_road_to_food():
    req=request(); sel=selection(req)
    session=RoutingSession(RoutingSettings(""),transport=lambda *a: pytest.fail("Unexpected I/O"))
    result=plan_trip_with_routing(RoutingRequest(schema_version="routing-v1",trip=req,travel_mode="walking"),
        settings=Settings("synthetic"),transport=lambda *a:draft(req,sel).model_dump_json(),routing_session=session)
    assert result.result.status=="partial" and result.result.schedule_check.status=="unknown"
    assert result.result.budget.total_estimate_kzt==4160
    assert result.legs[0].unknown_reason=="MISSING_KEY" and result.routing_requests==0


def test_ui_saved_actionable_budget_shows_food_prices_and_no_new_calls(monkeypatch):
    import src.routing as api
    monkeypatch.setattr(api, "plan_trip_with_routing", lambda *a,**k: pytest.fail("Unexpected new API call"))
    app = AppTest.from_file(str(Path(__file__).parents[1]/"app.py"))
    app.session_state["routing_result"] = offline_result().model_dump(mode="json")
    app.run(timeout=20)
    assert not app.exception
    assert app.selectbox(key="visitor_category").value is None
    visible = " ".join(str(e.value) for group in (app.caption, app.markdown, app.subheader) for e in group)
    assert "Qaganat" in visible and "2 660" in visible and "1 500" in visible
    assert "Опубликованные цены: 1 500" in visible and "Обоснованные оценки: 2 660" in visible
    assert "НЕ опубликованная цена в зале" in visible
    assert any(e.label == "Плановая оценка" and e.value == "4 160 KZT" for e in app.metric)
    assert "Расчётный остаток: 5 840 KZT" in visible
    assert not any(e.label == "Полная оценка" for e in app.metric)
    assert "Маршрут и бюджет проверены." not in visible

    # Collapsed expanders also exist in AppTest's tree. Exclude their contents
    # to verify that the source and caveat are visible next to the meal itself.
    from streamlit.testing.v1.element_tree import Block
    def outside_expanders(node):
        if isinstance(node, Block):
            if node.type == "expander":
                return []
            return [value for child in node.children.values() for value in outside_expanders(child)]
        if node.type in {"markdown", "caption", "subheader"}:
            return [str(node.value)]
        return []
    visible_without_details = " ".join(outside_expanders(app.main))
    assert "Qaganat Достык" in visible_without_details and "Орама" in visible_without_details
    assert "https://wolt.com/ru/kaz/almaty/restaurant/qaganat-dostyk" in visible_without_details
    assert "меню доставки" in visible_without_details and "доплаты" in visible_without_details
    assert "не подтверждены" in visible_without_details
    app.run(timeout=20)
    assert not app.exception


def test_saved_historical_trip_results_still_parse():
    paths=list((Path(__file__).parents[1]/"eval"/"runs").glob("*/q*/trip-result.json"))
    assert paths
    for path in paths:
        TripResult.model_validate_json(path.read_text(encoding="utf-8"))


def test_ui_renders_fractional_budget_without_rounding_or_progress_type_error():
    # A synthetic price change isolates UI money rendering, not a new real tariff.
    envelope = offline_result().model_dump(mode="json")
    result = envelope["result"]
    entry = next(i for i in result["budget"]["items"] if i["category"] == "entry")
    entry.update(unit_amount_kzt="932.14", amount_kzt="932.14")
    result["budget"].update(known_subtotal_kzt="3592.14",total_estimate_kzt="3592.14",remaining_kzt="6407.86")
    result["itinerary"][0].update(known_subtotal_kzt="3592.14",total_estimate_kzt="3592.14")
    app = AppTest.from_file(str(Path(__file__).parents[1]/"app.py"))
    app.session_state["routing_result"] = envelope
    app.run(timeout=20)
    assert not app.exception
    assert any(e.value == "3 592,14 KZT" for e in app.metric)
    assert any("932,14" in e.value for e in app.markdown)


def test_transfer_minutes_stay_strict_integers():
    with pytest.raises(ValidationError):
        Transfer(from_activity_id="a",to_activity_id="b",duration_minutes="12.34",
                 method="catalog_estimate",cost_basis_ids=[])
