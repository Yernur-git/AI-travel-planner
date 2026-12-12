"""Offline AppTest checks for the routing UI (routing-v1).

No Gemini, no ORS and no network: the real routing backend runs with a fake
Gemini draft and either the saved ORS evidence replay or explicit synthetic
failures. Any socket connection or real HTTP transport fails the test.
"""
from datetime import date
import json
from pathlib import Path
import socket

import pytest
from streamlit.testing.v1 import AppTest

import src.ai.gemini as gemini_module
import src.planner.service as planner_service
import src.routing as routing_api
import src.routing.provider as provider_module
from src.routing import RoutingResult
from src.ui.routing import BRIDGE_NOTE, CC_BY_SA_URL, OSM_COPYRIGHT_URL, UNKNOWN_REASON_MESSAGES

from routing_ui_fixtures import (
    START, UnplannedIO, build_routing_result, plan_offline, synthetic_error_transport,
)

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def forbid_io(monkeypatch):
    """Any unplanned network, ORS or Gemini call aborts the test."""
    def refuse(*args, **kwargs):
        raise UnplannedIO("unplanned I/O")
    real_connect = socket.socket.connect

    def guarded_connect(self, address, *args, **kwargs):
        # Windows asyncio builds its event loop on a loopback socketpair; that is
        # in-process and not a network call. Everything else is refused.
        host = address[0] if isinstance(address, tuple) else address
        if host in {"127.0.0.1", "::1"}:
            return real_connect(self, address, *args, **kwargs)
        raise UnplannedIO("unplanned I/O")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(provider_module, "http_transport", refuse)
    monkeypatch.setattr(gemini_module, "gemini_transport", refuse)
    monkeypatch.setattr(planner_service, "gemini_transport", refuse)
    monkeypatch.setattr(planner_service, "load_settings", refuse)
    monkeypatch.delenv("ORS_API_KEY", raising=False)


class Service:
    """Patched routing API: real backend offline, counted calls."""
    def __init__(self, monkeypatch, *, routing_transport=None, api_key="offline-fixture", fail=None):
        self.requests = []
        self.ors_calls = []
        self.gemini_calls = 0

        def fake(routing_request):
            self.requests.append(routing_request)
            if fail is not None:
                raise fail
            result, _, calls, gemini = plan_offline(
                routing_request, routing_transport=routing_transport, api_key=api_key)
            self.ors_calls.extend(calls)
            self.gemini_calls += gemini
            return result

        monkeypatch.setattr(routing_api, "plan_trip_with_routing", fake)


def text(app):
    parts = []  # non-breaking spaces normalised for readable asserts
    for kind in ("markdown", "caption", "subheader", "warning", "error", "info"):
        parts.extend(str(item.value) for item in app.get(kind))
    return "\n".join(parts).replace("\u00a0", " ")


def submit(app, mode="walking", days=2):
    app.date_input(key="start_date").set_value(START)
    app.date_input(key="end_date").set_value(date.fromordinal(START.toordinal() + days - 1))
    app.multiselect(key="interests").set_value(["culture", "walking"])
    if mode is not None:
        app.radio(key="travel_mode").set_value(mode)
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    return app


def saved(app, result):
    app.session_state["routing_result"] = result.model_dump(mode="json")
    app.session_state["test_fixture"] = True
    app.run()
    assert not app.exception
    return app


def test_travel_mode_is_required_single_choice_without_default(monkeypatch):
    service = Service(monkeypatch)
    app = AppTest.from_file(APP, default_timeout=30).run()
    radio = app.radio(key="travel_mode")
    assert radio.value is None
    assert radio.options == ["Пешком", "Велосипед", "Машина", "Такси"]
    submit(app, mode=None)
    assert "Выберите способ передвижения" in app.error[0].value
    assert service.requests == []
    assert "routing_result" not in app.session_state


@pytest.mark.parametrize("mode,label", [("walking", "Пешком"), ("cycling", "Велосипед"),
                                        ("car", "Машина"), ("taxi", "Такси")])
def test_submit_calls_routing_once_and_saves_whole_envelope(monkeypatch, mode, label):
    service = Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), mode)
    assert len(service.requests) == 1
    request = service.requests[0]
    assert request.schema_version == "routing-v1" and request.travel_mode == mode
    assert request.trip.start_date == START and request.trip.budget_kzt == 30000
    stored = app.session_state["routing_result"]
    restored = RoutingResult.model_validate(stored)
    assert restored.travel_mode == mode and restored.routing_requests == 1
    assert len(service.ors_calls) == 1 and service.gemini_calls == 1
    rendered = text(app)
    assert f"Передвижение: {label}" in rendered
    hero = [item.value for item in app.markdown if "путешественник" in str(item.value)]
    assert hero and hero[0].endswith(f"· {label}")
    # Partial status stays visible even with one successful road leg.
    assert any(item.value == "Маршрут проверен частично" for item in app.subheader)
    assert "Пробки, час пик и различия будней и выходных не учтены" in rendered
    assert "без подачи машины и цены" in rendered
    assert OSM_COPYRIGHT_URL in rendered and CC_BY_SA_URL in rendered
    assert "HTTP 200" not in rendered and "None" not in rendered


def test_known_leg_numbers_come_from_saved_ors_answer(monkeypatch):
    Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), "walking")
    rendered = text(app)
    # Saved real smoke: 630.2 m / 453.7 s → 8 min + reserve 5 = 13 min.
    assert "Нижняя граница между известными местами · Пешком · 630 м · 8 мин в пути + резерв 5 мин = 13 мин" in rendered
    assert "Отправление 19 декабря, 11:00 · прибытие ≈ 19 декабря, 11:08 · с резервом ≈ 19 декабря, 11:13" in rendered
    assert "Это оценка, а не гарантированное прибытие." in rendered
    assert "Окно в расписании: 20 мин" in rendered
    assert BRIDGE_NOTE in rendered
    # Adjacent unknown legs around the meal stay visible.
    assert rendered.count("Пешком · расстояние и время неизвестны") == 2
    assert rendered.count(UNKNOWN_REASON_MESSAGES["MISSING_COORDINATES"]) == 2
    # checked_at of the saved ORS answer, shown in Almaty time.
    assert "Дорожные оценки получены: 12 декабря, 22:48 (время Алматы)" in rendered


def test_cycling_uses_its_own_saved_answer(monkeypatch):
    Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), "cycling")
    rendered = text(app)
    assert "Велосипед · 647 м · 5 мин в пути + резерв 5 мин = 10 мин" in rendered
    assert "630 м" not in rendered


@pytest.mark.parametrize("mode", ["car", "taxi"])
def test_car_and_taxi_show_point_not_found_and_never_research_points(monkeypatch, mode):
    service = Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), mode)
    rendered = text(app)
    assert UNKNOWN_REASON_MESSAGES["POINT_NOT_FOUND"] in rendered
    assert "(HTTP 404 · код ORS 2010)" in rendered
    # The separate research road points (1053.7 m / 144 s) are never substituted.
    assert "1,1 км" not in rendered and "1053" not in rendered and "1054" not in rendered
    assert "мин в пути" not in rendered
    coords = service.ors_calls[0][1]
    assert coords == ((76.953611, 43.258889), (76.9552, 43.2632))
    leg = next(l for l in app.session_state["routing_result"]["legs"] if l["via_activity_ids"])
    assert leg["distance_m"] is None and leg["required_minutes"] is None
    # Transport money stays unknown: no bus reserve, no taxi price.
    budget = app.session_state["routing_result"]["result"]["budget"]
    assert all(i["amount_kzt"] is None for i in budget["items"] if i["category"] == "transport")


def test_rerun_day_switch_and_expanders_make_no_service_or_network_calls(monkeypatch):
    service = Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), "walking")
    stored = json.dumps(app.session_state["routing_result"], sort_keys=True)
    counts = (len(service.requests), len(service.ors_calls), service.gemini_calls)
    assert counts == (1, 1, 1)
    day1 = text(app)
    assert BRIDGE_NOTE in day1

    app.run()
    app.radio(key="selected_trip_day").set_value(date(2026, 12, 20)).run()
    assert not app.exception
    day2 = text(app)
    assert BRIDGE_NOTE not in day2 and "630 м" not in day2
    assert day2.count(UNKNOWN_REASON_MESSAGES["MISSING_COORDINATES"]) == 2
    assert "20 декабря, 11:30" in day2  # departure after the museum on day 2
    app.radio(key="selected_trip_day").set_value(START).run()
    assert "630 м" in text(app)
    app.run()
    assert (len(service.requests), len(service.ors_calls), service.gemini_calls) == counts
    assert json.dumps(app.session_state["routing_result"], sort_keys=True) == stored


def test_saved_json_restores_without_service_or_settings(monkeypatch):
    def refuse(*args, **kwargs):
        raise UnplannedIO("service called while restoring")
    monkeypatch.setattr(routing_api, "plan_trip_with_routing", refuse)
    monkeypatch.setattr(provider_module, "load_routing_settings", refuse)
    result, *_ = build_routing_result("walking")
    restored = RoutingResult.model_validate_json(result.model_dump_json())
    app = saved(AppTest.from_file(APP, default_timeout=30), restored)
    assert "630 м" in text(app)
    assert any("ТЕСТОВЫЙ ПРИМЕР" in item.value for item in app.warning)


@pytest.mark.parametrize("code,http,ors,diagnostic", [
    ("HTTP_NOT_FOUND", 404, None, "(HTTP 404)"),
    ("POINT_NOT_FOUND", 404, 2010, "(HTTP 404 · код ORS 2010)"),
    ("NO_ROUTE", 404, 2009, "(HTTP 404 · код ORS 2009)"),
    ("ROUTE_REJECTED", 400, 2003, "(HTTP 400 · код ORS 2003)"),
    ("ACCESS_DENIED", 403, None, "(HTTP 403)"),
    ("QUOTA_EXCEEDED", 429, None, "(HTTP 429)"),
    ("API_ERROR", 500, None, "(HTTP 500)"),
    ("TIMEOUT", None, None, None),
    ("NETWORK_ERROR", None, None, None),
    ("INVALID_RESPONSE", None, None, None),
])
def test_unknown_reasons_show_only_safe_numbers(code, http, ors, diagnostic):
    transport = synthetic_error_transport(code, http_status=http, provider_error_code=ors)
    result, session, calls, _ = build_routing_result("car", routing_transport=transport)
    assert len(calls) == 1
    app = saved(AppTest.from_file(APP, default_timeout=30), result)
    rendered = text(app)
    assert f"Причина: {UNKNOWN_REASON_MESSAGES[code]}" in rendered
    if diagnostic:
        assert diagnostic in rendered
    else:
        assert "HTTP" not in rendered.replace("https", "")
    assert "код ORS" in rendered if ors is not None else "код ORS" not in rendered
    assert "HTTP 200" not in rendered and "None" not in rendered
    assert any("Маршрут проверен частично" == item.value for item in app.subheader)


def test_missing_key_and_request_limit_explained_without_http():
    result, session, calls, _ = build_routing_result("walking", api_key="")
    assert calls == [] and result.routing_requests == 0
    rendered = text(saved(AppTest.from_file(APP, default_timeout=30), result))
    assert UNKNOWN_REASON_MESSAGES["MISSING_KEY"] in rendered
    assert "HTTP" not in rendered.replace("https", "")
    result, *_ = build_routing_result("walking", routing_transport=synthetic_error_transport("REQUEST_LIMIT"))
    assert UNKNOWN_REASON_MESSAGES["REQUEST_LIMIT"] in text(saved(AppTest.from_file(APP, default_timeout=30), result))


def test_zero_values_are_shown_not_treated_as_unknown():
    zero = lambda *a: {"routes": [{"summary": {"distance": 0, "duration": 0}}]}
    result, *_ = build_routing_result("walking", routing_transport=zero)
    rendered = text(saved(AppTest.from_file(APP, default_timeout=30), result))
    assert "Пешком · 0 м · 0 мин в пути + резерв 5 мин = 5 мин" in rendered
    assert "прибытие ≈ 19 декабря, 11:00 · с резервом ≈ 19 декабря, 11:05" in rendered


def test_long_trip_one_day_and_cleanup_after_internal_failure(monkeypatch):
    service = Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), "walking", days=1)
    assert "630 м" in text(app)
    secret = "synthetic-secret-trace"
    Service(monkeypatch, fail=RuntimeError(secret))
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    rendered = text(app)
    assert "внутренней ошибки планирования" in rendered
    assert secret not in rendered
    assert "630 м" not in rendered and BRIDGE_NOTE not in rendered
    assert "routing_result" not in app.session_state and "trip_result" not in app.session_state
    assert len(app.json) == 0
    # The next valid submit clears the error.
    Service(monkeypatch)
    app.form_submit_button(key="submit_trip").click().run()
    assert "внутренней ошибки" not in text(app) and "630 м" in text(app)


def test_service_error_and_invalid_form_leave_no_old_legs(monkeypatch):
    Service(monkeypatch)
    app = submit(AppTest.from_file(APP, default_timeout=30).run(), "walking")
    assert BRIDGE_NOTE in text(app)
    # Exhausted repairs: service_error with no itinerary and no legs.
    Service(monkeypatch, routing_transport=lambda *a: {"routes": [{"summary": {"distance": 5000.0, "duration": 3000.0}}]})
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    stored = app.session_state["routing_result"]
    assert stored["result"]["status"] == "service_error" and stored["legs"] == []
    rendered = text(app)
    assert any(item.value == "Ошибка сервиса" for item in app.subheader)
    assert BRIDGE_NOTE not in rendered and "мин в пути" not in rendered
    # Invalid form clears everything and calls nothing.
    app.date_input(key="end_date").set_value(date(2026, 12, 1))
    app.form_submit_button(key="submit_trip").click().run()
    assert "не может быть раньше" in app.error[0].value
    assert "routing_result" not in app.session_state and len(app.json) == 0


def test_legacy_result_without_mode_gets_no_transport(monkeypatch):
    from src.demo import build_demo
    _, legacy = build_demo()
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["trip_result"] = legacy.model_dump(mode="json")
    app.run()
    assert not app.exception
    rendered = text(app)
    assert "Передвижение:" not in rendered
    for label in ("Пешком", "Велосипед", "Машина", "Такси"):
        assert f"· {label}" not in rendered


def test_corrupt_saved_envelope_is_refused(monkeypatch):
    result, *_ = build_routing_result("walking")
    payload = result.model_dump(mode="json")
    leg = next(l for l in payload["legs"] if l["required_minutes"] is not None)
    leg["required_minutes"] = 1  # contradicts duration + buffer
    app = AppTest.from_file(APP, default_timeout=30)
    app.session_state["routing_result"] = payload
    app.run()
    assert not app.exception
    assert "не соответствует контракту" in app.error[0].value
    assert "630 м" not in text(app)
