"""Render validated TripResult values in Streamlit."""

import streamlit as st

from src.contracts.models import Issue, Source, TripResult

STATUS_LABELS = {
    "ok": "Маршрут проверен",
    "partial": "Маршрут проверен частично",
    "infeasible": "Не удалось составить допустимый маршрут",
    "invalid_request": "Проверьте параметры запроса",
    "service_error": "Ошибка сервиса",
}
SCHEDULE_LABELS = {"valid": "проверено", "invalid": "есть нарушения", "unknown": "неизвестно"}
BUDGET_LABELS = {
    "within_budget": "в пределах бюджета",
    "over_budget": "превышает бюджет",
    "unknown": "неизвестно",
}
CATEGORY_LABELS = {"entry": "билеты", "food": "питание", "transport": "местный транспорт"}
COST_KIND_LABELS = {
    "published_price": "Опубликованная цена",
    "editorial_estimate": "Редакционная оценка",
    "unknown": "Сумма неизвестна",
}
KIND_LABELS = {"visit": "Посещение", "meal": "Приём пищи", "break": "Перерыв"}
ISSUE_MESSAGES = {
    "MISSING_DAY": "В маршруте отсутствует один из дней поездки.",
    "UNEXPECTED_DAY": "В маршруте указан день вне выбранного периода.",
    "ACTIVITY_ORDER": "Время начала активностей указано не по порядку.",
    "TIME_OVERLAP": "Время этой активности пересекается с другой.",
    "UNKNOWN_PLACE": "Место не найдено в каталоге; сведения о нём не подтверждены.",
    "REPEATED_PLACE": "Место запланировано повторно без указанного основания.",
    "VISIT_TOO_SHORT": "Запланированное время посещения меньше рекомендованной длительности.",
    "UNKNOWN_OPENING_HOURS": "Часы работы на эту дату неизвестны.",
    "OUTSIDE_OPENING_HOURS": "Активность не укладывается в известные часы работы.",
    "INVALID_TRANSFER": "Переход не соответствует последовательности активностей.",
    "DUPLICATE_TRANSFER": "Для одной пары активностей указан повторный переход.",
    "MISSING_TRANSFER": "Переход между соседними активностями не указан.",
    "UNKNOWN_TRANSFER_TIME": "Время перехода неизвестно; маршрут не подтверждает его длительность.",
    "INSUFFICIENT_TRANSFER_TIME": "Запаса времени на переход недостаточно по оценке каталога.",
    "MISSING_COST_BASIS": "Для этой позиции не найдено ценовое основание; сумма неизвестна.",
    "COST_CATEGORY_MISMATCH": "Ценовое основание не соответствует виду расхода; сумма неизвестна.",
    "MISSING_COST": "Стоимость этой позиции неизвестна.",
    "DUPLICATE_COST_REFERENCE": "Повторная ссылка на одну стоимость учтена один раз.",
    "UNEXPECTED_COST_REFERENCE": "Для перерыва указана неожиданная стоимость.",
    "MISSING_DAILY_MEAL": "В этот день не запланирован приём пищи; дневные расходы на питание неизвестны.",
    "NON_ADJACENT_TRANSFER": "Переход не соединяет соседние активности маршрута.",
    "OVER_BUDGET": "Известные расходы превышают лимит поездки.",
}
NOTICE_MESSAGES = {
    "CATALOG_SNAPSHOT": "Каталог является снимком: будущие цены и часы работы не гарантированы.",
    "FOOD_COVERAGE_UNVERIFIED": (
        "Стоимость приёма пищи относится только к одному приёму; полнота питания за день "
        "не подтверждена."
    ),
    "TRANSPORT_RESERVE": (
        "Редакционный транспортный резерв применим только к сценарию из основания. "
        "Он не является гарантированной ценой для посетителя, не задаёт верхний предел, "
        "не подтверждает цену такси или метро и не проверяет время перехода."
    ),
}
ERROR_MESSAGES = {
    "INVALID_REQUEST": "Запрос не прошёл проверку. Проверьте даты, бюджет и интересы.",
    "PLANNING_ATTEMPTS_EXHAUSTED": (
        "За ограниченное число попыток не получен пригодный маршрут. Это не доказывает "
        "невозможность поездки; попробуйте изменить запрос."
    ),
    "DATA_ERROR": "Не удалось обработать данные маршрута.",
    "CONFIG_ERROR": "Не удалось прочитать настройки планирования.",
    "MISSING_API_KEY": "Для планирования не настроен ключ сервиса.",
    "UNSUPPORTED_MODEL": "Выбрана неподдерживаемая модель планирования.",
    "ACCESS_DENIED": "Сервис отказал в доступе. Проверьте настройки доступа.",
    "QUOTA_EXHAUSTED": "Доступная квота сервиса исчерпана.",
    "MODEL_UNAVAILABLE": "Модель планирования недоступна.",
    "PROVIDER_REJECTED": "Сервис отклонил запрос.",
    "SERVICE_UNAVAILABLE": "Сервис планирования недоступен. Попробуйте позже.",
    "INVALID_RESPONSE": "Ответ сервиса не прошёл проверку; маршрут не выдан.",
    "EMPTY_CATALOG_SELECTION": "В каталоге не найдено подходящих мест для запроса.",
}
INTEREST_LABELS = {
    "culture": "Культура",
    "history": "История",
    "nature": "Природа",
    "food": "Еда",
    "walking": "Прогулки",
}
MODE_LABELS = {"ai": "AI", "baseline": "базовый алгоритм", "demo": "демонстрационные данные"}
ZERO_KNOWN_PART_NOTE = (
    "только подтверждённая часть; это не значит, что поездка бесплатна"
)
UNKNOWN_ISSUE_MESSAGE = "Проверка обнаружила замечание; подробности доступны в полном JSON."
UNKNOWN_WARNING_MESSAGE = "Есть предупреждение; подробности доступны в полном JSON."
UNKNOWN_ERROR_MESSAGE = "Не удалось обработать результат; подробности доступны в полном JSON."


def _money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def _source_links(source_ids: list[str], sources: dict[str, Source]) -> None:
    for source_id in source_ids:
        source = sources.get(source_id)
        if source is not None:
            st.markdown(
                f"[{source.title}]({source.url}) — {source.publisher}; "
                f"проверено {source.checked_at.date().isoformat()}"
            )


def _activity_label(activity_id: str | None, activities: dict[str, str]) -> str:
    if activity_id is None:
        return "активность не указана"
    return activities.get(activity_id, "активность не найдена")


def _issues(issues: list[Issue], activities: dict[str, str] | None = None) -> None:
    activities = activities or {}
    for issue in issues:
        context = []
        if issue.date is not None:
            context.append(issue.date.isoformat())
        if issue.activity_id:
            context.append(_activity_label(issue.activity_id, activities))
        message = ISSUE_MESSAGES.get(issue.code, UNKNOWN_ISSUE_MESSAGE)
        prefix = f"{' · '.join(context)}: " if context else ""
        st.write(f"{prefix}{message}")


def _warning_message(code: str) -> str:
    return NOTICE_MESSAGES.get(code, ISSUE_MESSAGES.get(code, UNKNOWN_WARNING_MESSAGE))


def _error_message(code: str) -> str:
    return ERROR_MESSAGES.get(code, ISSUE_MESSAGES.get(code, UNKNOWN_ERROR_MESSAGE))


def render_trip_result(result: TripResult, *, test_fixture: bool = False) -> None:
    """Display itinerary, provenance, budget and every contract status."""
    activity_names: dict[str, str] = {}
    for day in result.itinerary or []:
        for activity in day.activities:
            if activity.place_name:
                activity_names[activity.activity_id] = (
                    f"{KIND_LABELS[activity.kind]} — {activity.place_name}"
                )
            else:
                activity_names[activity.activity_id] = (
                    KIND_LABELS[activity.kind]
                    if activity.kind != "visit"
                    else "Место не указано"
                )

    if test_fixture:
        st.warning("ТЕСТОВЫЙ ПРИМЕР: синтетические данные только для проверки отображения.")
        st.caption("Источник результата: синтетическая AppTest-фикстура.")
    else:
        st.caption(f"Источник результата: {MODE_LABELS[result.metadata.mode]}.")

    st.subheader(STATUS_LABELS[result.status])
    if result.status in {"invalid_request", "service_error"} and result.errors:
        st.write(_error_message(result.errors[0].code))
    else:
        st.write(result.message)

    if result.status == "partial":
        st.warning("Маршрут проверен не полностью; неизвестные данные не считаются подтверждёнными.")
    elif result.status in {"infeasible", "invalid_request", "service_error"}:
        st.info("Маршрут не сформирован.")

    if result.warnings:
        st.markdown("#### Предупреждения")
        for warning in result.warnings:
            st.warning(_warning_message(warning.code))

    if result.errors:
        st.markdown("#### Ошибки")
        for error in result.errors:
            details = []
            if error.field:
                field_label = {
                    "start_date": "дата начала",
                    "end_date": "дата окончания",
                    "budget_kzt": "бюджет",
                    "interests": "интересы",
                }.get(error.field, "параметр запроса")
                details.append(f"поле: {field_label}")
            if error.activity_id:
                details.append(f"активность: {_activity_label(error.activity_id, activity_names)}")
            suffix = f" ({'; '.join(details)})" if details else ""
            st.error(f"{_error_message(error.code)}{suffix}")

    if result.request is not None:
        st.caption(
            f"Даты: {result.request.start_date.isoformat()} — "
            f"{result.request.end_date.isoformat()} · "
            f"Бюджет поездки: {_money(result.request.budget_kzt)} KZT · "
            f"Интересы: {', '.join(INTEREST_LABELS[item] for item in result.request.interests)}"
        )

    sources = {source.source_id: source for source in result.sources}
    if result.itinerary is not None:
        st.markdown("### Маршрут по дням")
        for day in result.itinerary:
            st.markdown(f"#### День {day.date.isoformat()}")
            known_part = f"Известная часть: {_money(day.known_subtotal_kzt)} KZT"
            if day.known_subtotal_kzt == 0:
                known_part += f" — {ZERO_KNOWN_PART_NOTE}"
            st.caption(
                f"{known_part} · "
                + (
                    f"оценка дня: {_money(day.total_estimate_kzt)} KZT"
                    if day.total_estimate_kzt is not None
                    else "итог дня неизвестен"
                )
            )
            for activity in day.activities:
                name = activity.place_name or (
                    KIND_LABELS[activity.kind] if activity.kind != "visit" else "Место не указано"
                )
                st.write(
                    f"**{activity.start_time}–{activity.end_time} · "
                    f"{KIND_LABELS[activity.kind]}: {name}**"
                )
                st.caption(activity.reason)
                _source_links(activity.source_ids, sources)

            for transfer in day.transfers:
                start = _activity_label(transfer.from_activity_id, activity_names)
                end = _activity_label(transfer.to_activity_id, activity_names)
                duration = (
                    f"{transfer.duration_minutes} мин"
                    if transfer.duration_minutes is not None
                    else "время неизвестно"
                )
                st.caption(f"Переход: {start} → {end} · {duration}")

    if result.schedule_check is not None:
        st.markdown("### Проверка расписания")
        st.write(f"Статус: {SCHEDULE_LABELS[result.schedule_check.status]}")
        _issues(result.schedule_check.issues, activity_names)

    if result.budget is not None:
        budget = result.budget
        st.markdown("### Расходы и бюджет")
        st.write(f"Лимит: {_money(budget.limit_kzt)} KZT")
        st.write(f"Статус бюджета: {BUDGET_LABELS[budget.budget_status]}")
        known_subtotal = f"Известная часть расходов: {_money(budget.known_subtotal_kzt)} KZT"
        if budget.known_subtotal_kzt == 0:
            known_subtotal += f" — {ZERO_KNOWN_PART_NOTE}"
        st.write(known_subtotal)
        st.write(
            "Итоговая оценка: "
            + (
                f"{_money(budget.total_estimate_kzt)} KZT"
                if budget.total_estimate_kzt is not None
                else "неизвестна"
            )
        )
        st.write(
            "Остаток бюджета: "
            + (
                f"{_money(budget.remaining_kzt)} KZT"
                if budget.remaining_kzt is not None
                else "неизвестен"
            )
        )
        with st.expander("Детализация расходов"):
            for item in budget.items:
                owner = ""
                if item.activity_id:
                    owner = f" · {_activity_label(item.activity_id, activity_names)}"
                elif item.from_activity_id and item.to_activity_id:
                    start = _activity_label(item.from_activity_id, activity_names)
                    end = _activity_label(item.to_activity_id, activity_names)
                    owner = f" · {start} → {end}"
                amount = (
                    f"{_money(item.amount_kzt)} KZT"
                    if item.amount_kzt is not None
                    else "неизвестна"
                )
                st.write(
                    f"{item.date.isoformat()} · {CATEGORY_LABELS[item.category]}{owner}: "
                    f"{amount} · {COST_KIND_LABELS[item.kind]}"
                )
                if item.assumption:
                    st.caption(f"Основание: {item.assumption}")
                _source_links(item.source_ids, sources)
            _issues(budget.issues, activity_names)

    st.markdown("### Источники")
    if result.sources:
        _source_links(list(sources), sources)
    else:
        st.write("Источники не указаны.")
