import json
from contextlib import contextmanager
from pathlib import Path
from datetime import date, timedelta

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import src.planner.service as planner_service
from src.contracts.models import TripRequest, TripResult
from src.demo import build_demo
from src.ui.results import (
    ISSUE_MESSAGES,
    NOTICE_MESSAGES,
    UNKNOWN_ISSUE_MESSAGE,
    UNKNOWN_WARNING_MESSAGE,
)


def _result_fixture(status):
    request, result = build_demo()
    payload = result.model_dump(mode="json")
    payload["message"] = f"Синтетический тестовый пример статуса {status}."

    if status == "ok":
        first_activity = payload["itinerary"][0]["activities"][0]
        meal_id = "app_test_meal"
        payload["itinerary"][0]["activities"].append(
            {
                "activity_id": meal_id,
                "kind": "meal",
                "place_id": None,
                "place_name": "Условный обед — тест",
                "start_time": "12:00",
                "end_time": "12:30",
                "reason": "Синтетические данные для AppTest.",
                "source_ids": [],
                "cost_basis_ids": [],
                "cost_item_ids": [],
            }
        )
        transport = next(item for item in payload["budget"]["items"] if item["category"] == "transport")
        transport.update(
            activity_id=None,
            from_activity_id=first_activity["activity_id"],
            to_activity_id=meal_id,
        )
        food = next(item for item in payload["budget"]["items"] if item["category"] == "food")
        food["activity_id"] = meal_id
        first_activity["cost_item_ids"] = [
            item["cost_item_id"]
            for item in payload["budget"]["items"]
            if item["activity_id"] == first_activity["activity_id"]
        ]
        first_activity["cost_basis_ids"] = [
            item["basis_id"]
            for item in payload["budget"]["items"]
            if item["activity_id"] == first_activity["activity_id"]
        ]
        payload["itinerary"][0]["activities"][1]["cost_item_ids"] = [food["cost_item_id"]]
        payload["itinerary"][0]["activities"][1]["cost_basis_ids"] = [food["basis_id"]]
        payload["itinerary"][0]["transfers"] = [
            {
                "from_activity_id": first_activity["activity_id"],
                "to_activity_id": meal_id,
                "duration_minutes": 15,
                "method": "catalog_estimate",
                "cost_basis_ids": [],
            }
        ]
        for item in payload["budget"]["items"]:
            item.update(
                unit_amount_kzt=100,
                amount_kzt=100,
                kind="editorial_estimate",
                assumption="Синтетические данные для AppTest.",
            )
        total = sum(item["amount_kzt"] for item in payload["budget"]["items"])
        payload["budget"].update(
            known_subtotal_kzt=total,
            unknown_cost_item_ids=[],
            total_estimate_kzt=total,
            budget_status="within_budget",
            remaining_kzt=request.budget_kzt - total,
            issues=[],
        )
        for day in payload["itinerary"]:
            day_total = sum(
                item["amount_kzt"]
                for item in payload["budget"]["items"]
                if item["date"] == day["date"]
            )
            day.update(known_subtotal_kzt=day_total, total_estimate_kzt=day_total)
        payload["schedule_check"] = {"status": "valid", "issues": []}
        payload["status"] = "ok"
        payload["sources"] = [
            {
                "source_id": "app_test_source",
                "url": "https://example.invalid/app-test",
                "title": "Синтетический источник",
                "publisher": "AppTest",
                "checked_at": "2026-01-01T00:00:00+05:00",
                "published_at": None,
                "valid_until": None,
                "supports": [
                    {
                        "entity_id": payload["itinerary"][0]["activities"][0]["place_id"],
                        "field": "name",
                        "value": "Тестовое место",
                    }
                ],
            }
        ]
        payload["itinerary"][0]["activities"][0]["source_ids"] = ["app_test_source"]
        next(item for item in payload["budget"]["items"] if item["category"] == "entry")[
            "source_ids"
        ] = ["app_test_source"]
        payload["metadata"].update(
            mode="ai",
            model="synthetic-app-test-fixture",
            catalog_version="synthetic-app-test-catalog",
            prompt_version="synthetic-app-test-prompt",
            attempts=1,
        )
    elif status not in {"partial"}:
        payload.update(
            status=status,
            request=None if status == "invalid_request" else payload["request"],
            itinerary=None,
            budget=None,
            schedule_check=None,
            sources=[],
            warnings=[],
            errors=[
                {
                    "code": f"TEST_{status.upper()}",
                    "message": f"Синтетическая ошибка для {status}.",
                    "field": "start_date" if status == "invalid_request" else None,
                    "activity_id": None,
                }
            ],
        )
    return payload


def _service_result(status):
    payload = _result_fixture(status)
    payload["metadata"].update(
        mode="ai",
        model="synthetic-app-test-service",
        catalog_version="synthetic-app-test-catalog",
        prompt_version="synthetic-app-test-prompt",
        attempts=1,
    )
    return TripResult.model_validate(payload)


def _patch_planner(monkeypatch, *statuses):
    calls = []
    results = iter(_service_result(status) for status in statuses)

    def fake_plan_trip(request):
        calls.append(request)
        payload = next(results).model_dump(mode="json")
        previous_start = date.fromisoformat(payload["request"]["start_date"])
        day_offset = (request.start_date - previous_start).days

        def shifted(value):
            return (date.fromisoformat(value) + timedelta(days=day_offset)).isoformat()

        for day in payload["itinerary"] or []:
            day["date"] = shifted(day["date"])
        if payload["budget"] is not None:
            payload["budget"]["limit_kzt"] = request.budget_kzt
            if payload["budget"]["remaining_kzt"] is not None:
                payload["budget"]["remaining_kzt"] += (
                    request.budget_kzt - payload["request"]["budget_kzt"]
                )
            for item in payload["budget"]["items"]:
                item["date"] = shifted(item["date"])
            for issue in payload["budget"]["issues"]:
                if issue["date"] is not None:
                    issue["date"] = shifted(issue["date"])
        if payload["schedule_check"] is not None:
            for issue in payload["schedule_check"]["issues"]:
                if issue["date"] is not None:
                    issue["date"] = shifted(issue["date"])
        payload["request"] = request.model_dump(mode="json")
        return TripResult.model_validate(payload)

    monkeypatch.setattr(planner_service, "plan_trip", fake_plan_trip)
    return calls


def _cost_kinds_fixture():
    payload = _result_fixture("partial")
    items = payload["budget"]["items"]
    published = next(item for item in items if item["category"] == "entry")
    estimate = next(item for item in items if item["category"] == "food")
    unknown = next(item for item in items if item["category"] == "transport")
    published.update(
        unit_amount_kzt=500,
        amount_kzt=500,
        kind="published_price",
        source_ids=["app_test_price_source"],
    )
    estimate.update(
        unit_amount_kzt=250,
        amount_kzt=250,
        kind="editorial_estimate",
        assumption=(
            "Синтетическое допущение AppTest: условная оценка 250 KZT за один приём пищи; "
            "фактическая цена не подтверждена."
        ),
    )
    budget = payload["budget"]
    budget.update(
        known_subtotal_kzt=750,
        unknown_cost_item_ids=[unknown["cost_item_id"]],
        issues=[
            {
                "code": "MISSING_COST",
                "message": "Синтетическая неизвестная стоимость транспорта.",
                "date": unknown["date"],
                "activity_id": unknown["activity_id"],
            }
        ],
    )
    payload["warnings"] = [
        {"code": "CATALOG_SNAPSHOT", "message": "Future published rates are not guaranteed."},
        {"code": "FOOD_COVERAGE_UNVERIFIED", "message": "Full daily food coverage is unknown."},
        {"code": "TRANSPORT_RESERVE", "message": "This estimate is not a guaranteed visitor price."},
        {"code": "UNRECOGNIZED_NOTICE", "message": "Untrusted free-form warning text."},
    ]
    payload["itinerary"][0].update(known_subtotal_kzt=750)
    payload["sources"] = [
        {
            "source_id": "app_test_price_source",
            "url": "https://example.invalid/published-price",
            "title": "Синтетический источник опубликованной цены",
            "publisher": "AppTest",
            "checked_at": "2026-01-01T00:00:00+05:00",
            "published_at": None,
            "valid_until": None,
            "supports": [
                {
                    "entity_id": published["basis_id"],
                    "field": "amount_kzt",
                    "value": "500",
                }
            ],
        }
    ]
    return payload


def test_trip_form_submits_validated_request_and_clears_old_result_on_error(monkeypatch):
    calls = _patch_planner(monkeypatch, "partial")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    assert not app.exception
    assert "может расходовать квоту Gemini" in app.warning[0].value
    assert any("жильё и дорога до Алматы исключены" in item.value for item in app.caption)
    app.date_input(key="start_date").set_value(date(2026, 12, 1))
    app.date_input(key="end_date").set_value(date(2026, 12, 1))
    app.number_input(key="budget_kzt").set_value(25000)
    app.multiselect(key="interests").set_value(["culture", "food"])
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert len(calls) == 1
    assert isinstance(calls[0], TripRequest)
    assert calls[0].budget_kzt == 25000
    assert calls[0].interests == ["culture", "food"]
    assert len(app.json) == 1
    result = json.loads(app.json[0].value)
    assert result["metadata"]["mode"] == "ai"
    assert result["request"]["budget_kzt"] == 25000
    assert result["request"]["interests"] == ["culture", "food"]
    assert result["status"] == "partial"
    assert result["budget"]["total_estimate_kzt"] is None
    assert any("Итоговая оценка: неизвестна" in item.value for item in app.markdown)

    app.date_input(key="end_date").set_value(date(2026, 11, 30))
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert "не может быть раньше" in app.error[0].value
    assert len(calls) == 1
    assert len(app.json) == 0
    assert "trip_result" not in app.session_state


def test_trip_form_rejects_more_than_three_days(monkeypatch):
    calls = _patch_planner(monkeypatch, "partial")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    start_date = date(2026, 12, 1)
    app.date_input(key="start_date").set_value(start_date)
    app.date_input(key="end_date").set_value(start_date)
    app.form_submit_button(key="submit_trip").click().run()
    assert len(app.json) == 1
    assert len(calls) == 1

    app.date_input(key="end_date").set_value(start_date + timedelta(days=3))
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert "от 1 до 3 календарных дней" in app.error[0].value
    assert len(calls) == 1
    assert len(app.json) == 0


def test_trip_form_rejects_end_date_before_start_date_without_calling_service(monkeypatch):
    calls = _patch_planner(monkeypatch)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    start_date = date(2026, 12, 2)
    app.date_input(key="start_date").set_value(start_date)
    app.date_input(key="end_date").set_value(start_date - timedelta(days=1))
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert "не может быть раньше" in app.error[0].value
    assert calls == []
    assert len(app.json) == 0


def test_trip_form_requires_an_interest_without_calling_service(monkeypatch):
    calls = _patch_planner(monkeypatch)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.multiselect(key="interests").set_value([])
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert "Выберите хотя бы один интерес" in app.error[0].value
    assert calls == []
    assert len(app.json) == 0


@pytest.mark.parametrize(
    ("status", "expected_heading"),
    [("ok", "Маршрут проверен"), ("partial", "Маршрут проверен частично")],
)
def test_service_result_is_rendered_without_regeneration_on_rerun(
    monkeypatch, status, expected_heading
):
    calls = _patch_planner(monkeypatch, status)
    spinner_messages = []

    @contextmanager
    def observe_spinner(message):
        spinner_messages.append(message)
        yield

    monkeypatch.setattr(st, "spinner", observe_spinner)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert len(calls) == 1
    assert spinner_messages == ["Составляем маршрут..."]
    assert any(item.value == expected_heading for item in app.subheader)

    app.run()
    assert not app.exception
    assert len(calls) == 1
    assert any(item.label == "Полный результат по контракту" for item in app.get("expander"))
    assert "trip_result" in app.session_state


def test_service_error_replaces_previous_route(monkeypatch):
    calls = _patch_planner(monkeypatch, "ok", "service_error")
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert any(item.value == "Маршрут проверен" for item in app.subheader)

    app.number_input(key="budget_kzt").set_value(30000)
    app.form_submit_button(key="submit_trip").click().run()
    assert not app.exception
    assert len(calls) == 2
    assert any(item.value == "Ошибка сервиса" for item in app.subheader)
    assert any("подробности доступны в полном JSON" in item.value for item in app.error)
    assert not any("Синтетическая ошибка" in item.value for item in app.error)
    assert not any(item.value == "Маршрут по дням" for item in app.markdown)
    assert app.session_state["trip_result"]["status"] == "service_error"


@pytest.mark.parametrize(
    ("status", "expected_heading"),
    [
        ("ok", "Маршрут проверен"),
        ("partial", "Маршрут проверен частично"),
        ("infeasible", "Не удалось составить допустимый маршрут"),
        ("invalid_request", "Проверьте параметры запроса"),
        ("service_error", "Ошибка сервиса"),
    ],
)
def test_app_displays_every_contract_status_as_synthetic_fixture(status, expected_heading):
    """Synthetic AppTest check for each TripResult status."""
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["trip_result"] = _result_fixture(status)
    app.session_state["test_fixture"] = True
    app.run()

    assert not app.exception
    assert any(item.value == expected_heading for item in app.subheader)
    assert any("ТЕСТОВЫЙ ПРИМЕР" in item.value for item in app.warning)
    if status == "partial":
        rendered = "\n".join(str(item.value) for item in app.get("markdown"))
        rendered += "\n" + "\n".join(str(item.value) for item in app.get("write"))
        assert "Итоговая оценка: неизвестна" in rendered
        assert "неизвестна · Сумма неизвестна" in rendered
        assert "Источники не указаны." in rendered
        assert "Итоговая оценка: 0 KZT" not in rendered
        note = "только подтверждённая часть; это не значит, что поездка бесплатна"
        assert any(note in item.value for item in app.caption)
        assert any(note in item.value for item in app.markdown)
    if status == "ok":
        assert any("https://example.invalid/app-test" in item.value for item in app.markdown)
        assert any("Синтетический источник" in item.value for item in app.markdown)
        assert any("10:00–11:00" in item.value and "Условное место" in item.value for item in app.markdown)
        assert any("Условный обед — тест" in item.value for item in app.markdown)
        assert any("15 мин" in item.value for item in app.caption)
        assert any("Итоговая оценка: 300 KZT" in item.value for item in app.markdown)
        assert not any(
            "это не значит, что поездка бесплатна" in item.value
            for item in [*app.caption, *app.markdown]
        )
    if status in {"infeasible", "invalid_request", "service_error"}:
        assert any("подробности доступны в полном JSON" in item.value for item in app.error)
        assert not any(item.value == "Маршрут по дням" for item in app.markdown)


def test_synthetic_app_displays_cost_kinds_and_editorial_assumption():
    """Synthetic AppTest check for estimates, assumptions, and warning localization."""
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["trip_result"] = _cost_kinds_fixture()
    app.session_state["test_fixture"] = True
    app.run()

    assert not app.exception
    expense_lines = [item.value for item in app.markdown]
    captions = [item.value for item in app.caption]
    assert any("500 KZT · Опубликованная цена" in line for line in expense_lines)
    assert any("250 KZT · Редакционная оценка" in line for line in expense_lines)
    assert any("Основание: Синтетическое допущение AppTest" in caption for caption in captions)
    assert any("фактическая цена не подтверждена" in caption for caption in captions)
    assert any("неизвестна · Сумма неизвестна" in line for line in expense_lines)
    assert any("https://example.invalid/published-price" in line for line in expense_lines)
    warnings = [item.value for item in app.warning]
    assert any("будущие цены и часы работы не гарантированы" in text for text in warnings)
    assert any("полнота питания за день не подтверждена" in text for text in warnings)
    assert any("гарантированной ценой для посетителя" in text for text in warnings)
    assert any("цену такси или метро" in text for text in warnings)
    assert any("подробности доступны в полном JSON" in text for text in warnings)
    assert not any("Future published rates" in text for text in warnings)
    assert not any("Untrusted free-form warning text" in text for text in warnings)


def test_synthetic_app_localizes_checks_and_never_renders_activity_ids():
    """Synthetic AppTest check that unknown codes and activity IDs stay out of visible UI."""
    payload = _cost_kinds_fixture()
    activity = payload["itinerary"][0]["activities"][0]
    activity_id = activity["activity_id"]
    issue_message = f"The activity {activity_id} is outside opening hours."
    payload["schedule_check"]["issues"] = [
        {
            "code": "OUTSIDE_OPENING_HOURS",
            "message": issue_message,
            "date": payload["itinerary"][0]["date"],
            "activity_id": activity_id,
        },
        {
            "code": "UNRECOGNIZED_CHECK",
            "message": "Untrusted free-form check details.",
            "date": payload["itinerary"][0]["date"],
            "activity_id": "unknown_private_activity_id",
        },
    ]
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["trip_result"] = payload
    app.session_state["test_fixture"] = True
    app.run()

    assert not app.exception
    visible = "\n".join(
        str(element.value)
        for collection in (
            app.markdown,
            app.get("write"),
            app.warning,
            app.error,
            app.caption,
        )
        for element in collection
    )
    assert "Активность не укладывается в известные часы работы." in visible
    assert f"{payload['itinerary'][0]['date']} · Посещение — Условное место" in visible
    assert "Проверка обнаружила замечание; подробности доступны в полном JSON." in visible
    assert "UNRECOGNIZED_CHECK" not in visible
    assert "Untrusted free-form check details." not in visible
    assert "unknown_private_activity_id" not in visible
    assert activity_id not in visible

    full_json = app.json[0].value
    assert "UNRECOGNIZED_CHECK" in full_json
    assert "Untrusted free-form check details." in full_json
    assert activity_id in full_json


def test_saved_result_renders_localized_details_without_changing_frozen_json():
    """Saved-result AppTest check; reads the frozen eval JSON without modifying it."""
    saved_path = (
        Path(__file__).resolve().parents[1]
        / "eval"
        / "results"
        / "live-e2e-2026-12-02"
        / "trip-result.json"
    )
    saved_payload = json.loads(saved_path.read_text(encoding="utf-8"))
    result = TripResult.model_validate(saved_payload)
    warning_codes = {notice.code for notice in result.warnings}
    issue_codes = {
        issue.code
        for issue in (
            *(result.schedule_check.issues if result.schedule_check else []),
            *result.budget.issues,
        )
    }
    codes = warning_codes | issue_codes

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state["trip_result"] = result.model_dump(mode="json")
    app.run()

    assert not app.exception
    visible = "\n".join(
        str(element.value)
        for collection in (
            app.markdown,
            app.get("write"),
            app.warning,
            app.error,
            app.caption,
        )
        for element in collection
    )
    for code in codes:
        expected = NOTICE_MESSAGES.get(
            code, ISSUE_MESSAGES.get(code, UNKNOWN_WARNING_MESSAGE)
        )
        assert expected in visible
    if warning_codes - set(NOTICE_MESSAGES) - set(ISSUE_MESSAGES):
        assert UNKNOWN_WARNING_MESSAGE in visible
    if issue_codes - set(ISSUE_MESSAGES):
        assert UNKNOWN_ISSUE_MESSAGE in visible

    for day in result.itinerary or []:
        for activity in day.activities:
            assert activity.activity_id not in visible
            expected_name = activity.place_name or (
                "Приём пищи" if activity.kind == "meal" else "Перерыв"
            )
            if activity.kind == "visit" and activity.place_name is None:
                expected_name = "Место не указано"
            assert expected_name in visible

    unknown_items = [item for item in result.budget.items if item.amount_kzt is None]
    assert unknown_items
    assert visible.count("неизвестна · Сумма неизвестна") >= len(unknown_items)
    assert "Итоговая оценка: неизвестна" in visible
    assert "Итоговая оценка: 0 KZT" not in visible
    for line in visible.splitlines():
        if "Сумма неизвестна" in line:
            assert "0 KZT" not in line

    for item in result.budget.items:
        if item.kind == "published_price":
            assert "Опубликованная цена" in visible
            assert f"{item.amount_kzt:,}".replace(",", " ") in visible
        if item.kind == "editorial_estimate":
            assert "Редакционная оценка" in visible
            if item.assumption:
                assert item.assumption in visible
    for item in result.budget.items:
        if item.assumption:
            assert item.assumption in visible
    transport_estimates = [
        item
        for item in result.budget.items
        if item.kind == "editorial_estimate" and item.category == "transport"
    ]
    if transport_estimates:
        assert "гарантированной ценой для посетителя" in visible
    else:
        transport_items = [
            item for item in result.budget.items if item.category == "transport"
        ]
        assert transport_items
        assert all(item.amount_kzt is None for item in transport_items)

    full_json = app.json[0].value
    for code in codes:
        assert code in full_json
    for day in result.itinerary or []:
        for activity in day.activities:
            assert activity.activity_id in full_json
