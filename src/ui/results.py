"""Render a validated trip result and optional, version-matched place details."""

import pandas as pd
import pydeck as pdk
import streamlit as st

from src.catalog.details import PlaceDetailsError, get_place_details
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
CATEGORY_LABELS = {"entry": "Билеты", "food": "Питание", "transport": "Транспорт"}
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
ZERO_KNOWN_PART_NOTE = "это только известная часть, а не бесплатная поездка"
UNKNOWN_ISSUE_MESSAGE = "Проверка обнаружила замечание; подробности доступны в диагностике."
UNKNOWN_WARNING_MESSAGE = "Есть предупреждение; подробности доступны в диагностике."
UNKNOWN_ERROR_MESSAGE = "Не удалось обработать результат; подробности доступны в диагностике."


def _money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def _source_line(source: dict | Source) -> None:
    if isinstance(source, Source):
        url = str(source.url)
        title = source.title
        publisher = source.publisher
        checked_at = source.checked_at.date().isoformat()
    else:
        url = source["url"]
        title = source["title"]
        publisher = source["publisher"]
        checked_at = source["checked_at"][:10]
    st.markdown(f"[{title}]({url}) — {publisher}; просмотрено {checked_at}")


def _source_links(source_ids: list[str], sources: dict[str, Source]) -> None:
    for source_id in dict.fromkeys(source_ids):
        source = sources.get(source_id)
        if source is not None:
            _source_line(source)


def _published_price_basis(item, source: Source) -> None:
    facts = [
        fact.value
        for fact in source.supports
        if fact.entity_id == item.basis_id and fact.field in {"amount_kzt", "price"}
    ]
    if facts:
        for fact in facts:
            st.caption(f"Условия в источнике: {fact}")
    else:
        st.caption("Условия опубликованной цены в записи не указаны; уточните их у источника.")


def _detail_sources(detail: dict) -> dict[str, dict]:
    return {source["source_id"]: source for source in detail.get("sources", [])}


def _load_place_details(result: TripResult) -> tuple[dict[str, dict | None], str | None]:
    place_ids = list(dict.fromkeys(
        activity.place_id
        for day in result.itinerary or []
        for activity in day.activities
        if activity.kind == "visit" and activity.place_id is not None
    ))
    if not place_ids:
        return {}, None
    if result.metadata.catalog_version is None:
        return {}, "У результата нет версии каталога; дополнительные сведения и координаты не подключены."
    try:
        return get_place_details(
            place_ids,
            expected_catalog_version=result.metadata.catalog_version,
        ), None
    except PlaceDetailsError:
        return {}, (
            "Дополнительные сведения места сейчас недоступны или относятся к другой версии каталога. "
            "Основные карточки маршрута сохранены."
        )


def _activity_names(result: TripResult) -> dict[str, str]:
    return {
        activity.activity_id: (
            f"{KIND_LABELS[activity.kind]} — {activity.place_name}"
            if activity.place_name
            else KIND_LABELS[activity.kind]
            if activity.kind != "visit"
            else "Место не указано"
        )
        for day in result.itinerary or []
        for activity in day.activities
    }


def _issue_text(issue: Issue, activities: dict[str, str]) -> str:
    context = []
    if issue.date is not None:
        context.append(issue.date.isoformat())
    if issue.activity_id:
        context.append(activities.get(issue.activity_id, "активность не найдена"))
    prefix = f"{' · '.join(context)}: " if context else ""
    return f"{prefix}{ISSUE_MESSAGES.get(issue.code, UNKNOWN_ISSUE_MESSAGE)}"


def _render_activity_costs(
    activity_id: str,
    result: TripResult,
    sources: dict[str, Source],
) -> None:
    if result.budget is None:
        return
    missing_meal_anchors = {
        (issue.date, issue.activity_id)
        for issue in result.budget.issues
        if issue.code == "MISSING_DAILY_MEAL"
    }
    items = [
        item
        for item in result.budget.items
        if item.activity_id == activity_id
        and not (
            item.category == "food"
            and (item.date, item.activity_id) in missing_meal_anchors
        )
    ]
    for item in items:
        amount = (
            f"{_money(item.amount_kzt)} KZT"
            if item.amount_kzt is not None
            else "неизвестно"
        )
        st.caption(
            f"{CATEGORY_LABELS[item.category]}: {amount} · {COST_KIND_LABELS[item.kind]}"
        )
        if item.assumption:
            st.caption(f"Основание: {item.assumption}")
        if item.kind == "published_price":
            linked_sources = [sources[sid] for sid in item.source_ids if sid in sources]
            for source in linked_sources:
                _published_price_basis(item, source)
                published = (
                    source.published_at.date().isoformat()
                    if source.published_at
                    else "не указана"
                )
                valid_until = (
                    source.valid_until.date().isoformat()
                    if source.valid_until
                    else "не указан"
                )
                st.caption(
                    f"Дата публикации: {published} · срок действия цены: {valid_until}"
                )
        _source_links(item.source_ids, sources)


def _render_photo(detail: dict) -> None:
    photo = detail.get("photo")
    if not photo or not photo.get("attribution"):
        return
    st.image(photo["url"], caption=photo["alt"], width="stretch")
    st.markdown(
        f"Фото: {photo['attribution']} · "
        f"[страница файла]({photo['page_url']}) · "
        f"[лицензия {photo['license']}]({photo['license_url']})"
    )
    if photo.get("changes") and photo["changes"] != "Без изменений":
        st.caption(f"Изменения изображения: {photo['changes']}")
    if photo.get("usage_requirements"):
        st.caption(f"Условия использования: {photo['usage_requirements']}")


def _render_place_references(detail: dict, detail_sources: dict[str, dict]) -> None:
    website = detail.get("official_website")
    if website:
        st.markdown(f"[Официальный сайт места]({website['url']})")
    for account in detail.get("social_links", []):
        st.markdown(
            f"[Аккаунт {account['platform']} (содержимое не проверено)]({account['url']})"
        )
    for review in detail.get("reviews", []):
        st.markdown(
            f"[Внешняя публикация: {review['title']}]({review['url']}) — "
            f"{review['author']}, {review['published_on']}"
        )
        st.caption(
            f"Мнение автора, не рекомендация проекта. "
            f"Проверено содержимое: {review['content_checked']}"
        )
        if review.get("summary"):
            st.write(review["summary"])
    refs = detail.get("field_source_ids", {})
    source_ids = [
        source_id
        for field in (
            "name", "address", "coordinates", "description", "highlights",
            "official_website", "social_links", "reviews", "photo", "notes",
        )
        for source_id in refs.get(field, [])
    ]
    for source_id in dict.fromkeys(source_ids):
        source = detail_sources.get(source_id)
        if source:
            _source_line(source)


def _render_place_card(
    activity,
    card_number: int | None,
    result: TripResult,
    details: dict[str, dict | None],
    sources: dict[str, Source],
) -> None:
    detail = details.get(activity.place_id) if activity.place_id else None
    detail = detail or {}
    title = activity.place_name or detail.get("name") or KIND_LABELS[activity.kind]
    detail_sources = _detail_sources(detail)
    with st.container(border=True):
        label = f"Место {card_number}" if card_number is not None else KIND_LABELS[activity.kind]
        st.caption(f"{label} · {activity.start_time}–{activity.end_time}")
        st.subheader(title)
        st.caption(KIND_LABELS[activity.kind])
        _render_photo(detail)
        if detail.get("address"):
            st.write(f"**Адрес:** {detail['address']}")
        st.write(f"**Почему выбрано:** {activity.reason}")
        if detail.get("description"):
            st.write(detail["description"])
            description_ids = detail.get("field_source_ids", {}).get("description", [])
            for source_id in description_ids:
                source = detail_sources.get(source_id)
                if source:
                    _source_line(source)
        if detail.get("highlights"):
            st.markdown("**Что посмотреть**")
            for highlight in detail["highlights"]:
                st.markdown(f"- {highlight}")
        for note in detail.get("notes", []):
            st.info(note)
        _render_activity_costs(activity.activity_id, result, sources)
        _source_links(activity.source_ids, sources)
        if detail:
            _render_place_references(detail, detail_sources)
        elif not activity.source_ids:
            st.caption("Источники не указаны.")


def _render_transfers(day, activities: dict[str, str]) -> None:
    for transfer in day.transfers:
        duration = (
            f"{transfer.duration_minutes} мин"
            if transfer.duration_minutes is not None
            else "время неизвестно"
        )
        st.caption(
            f"Переход: {activities.get(transfer.from_activity_id, 'активность не найдена')} → "
            f"{activities.get(transfer.to_activity_id, 'активность не найдена')} · {duration}"
        )


def _render_route(
    result: TripResult,
    container,
    details: dict[str, dict | None],
    detail_warning: str | None,
    sources: dict[str, Source],
    test_fixture: bool,
) -> None:
    activity_names = _activity_names(result)
    with container:
        st.subheader("Маршрут")
        st.caption(
            f"Режим: {MODE_LABELS[result.metadata.mode]}"
            + (f" · попыток генерации: {result.metadata.attempts}" if result.metadata.mode == "ai" else "")
        )
        if test_fixture:
            st.warning("ТЕСТОВЫЙ ПРИМЕР: синтетические данные только для проверки отображения.")
        if result.metadata.mode == "demo":
            st.info("Демонстрационные данные: это не маршрут Gemini или проверенный план.")
        st.subheader(STATUS_LABELS[result.status])
        if result.status in {"invalid_request", "service_error"} and result.errors:
            st.error(ERROR_MESSAGES.get(result.errors[0].code, UNKNOWN_ERROR_MESSAGE))
        else:
            st.write(result.message)
        if result.status == "partial":
            st.warning(
                "Маршрут проверен не полностью. Неизвестные часы, переходы и расходы "
                "не подтверждены; соответствие бюджету не гарантируется."
            )
        elif result.status in {"infeasible", "invalid_request", "service_error"}:
            st.info("Маршрут не сформирован.")
        for warning in result.warnings:
            st.warning(NOTICE_MESSAGES.get(warning.code, UNKNOWN_WARNING_MESSAGE))
        for error in result.errors:
            if result.status not in {"invalid_request", "service_error"}:
                st.error(ERROR_MESSAGES.get(error.code, UNKNOWN_ERROR_MESSAGE))
        if detail_warning:
            st.warning(detail_warning)
        elif any(value is None for value in details.values()):
            st.caption("Для некоторых мест в справочнике нет дополнительных сведений.")

        if result.request is not None:
            st.caption(
                f"{result.request.start_date.isoformat()} — {result.request.end_date.isoformat()} · "
                f"{_money(result.request.budget_kzt)} KZT на всю поездку · "
                f"{', '.join(INTEREST_LABELS[interest] for interest in result.request.interests)}"
            )

        if result.itinerary:
            dates = [day.date for day in result.itinerary]
            selected_date = st.radio(
                "День маршрута",
                options=dates,
                format_func=lambda value: f"День {dates.index(value) + 1} · {value.isoformat()}",
                horizontal=True,
                key="selected_trip_day",
                label_visibility="collapsed",
            )
            day = next(item for item in result.itinerary if item.date == selected_date)
            known_part = f"Известные расходы дня: {_money(day.known_subtotal_kzt)} KZT"
            if day.known_subtotal_kzt == 0:
                known_part += f" · {ZERO_KNOWN_PART_NOTE}"
            estimate = (
                f"оценка дня: {_money(day.total_estimate_kzt)} KZT"
                if day.total_estimate_kzt is not None
                else "полная сумма дня неизвестна"
            )
            st.caption(f"{known_part} · {estimate}")
            if result.schedule_check:
                st.caption(f"Проверка расписания: {SCHEDULE_LABELS[result.schedule_check.status]}")
            card_number = 0
            for activity in day.activities:
                if activity.kind == "visit" and activity.place_id:
                    card_number += 1
                _render_place_card(
                    activity,
                    card_number if activity.kind == "visit" and activity.place_id else None,
                    result,
                    details,
                    sources,
                )
            _render_transfers(day, activity_names)
            if result.schedule_check and result.schedule_check.issues:
                with st.expander("Замечания проверки расписания"):
                    for issue in result.schedule_check.issues:
                        st.write(_issue_text(issue, activity_names))


def _render_map(result: TripResult, details: dict[str, dict | None]) -> None:
    st.subheader("Карта")
    st.caption("Только реальные координаты из каталога. Линия и время маршрута не моделируются.")
    if not result.itinerary:
        st.info("Карта появится для результата с построенным маршрутом.")
        return
    selected_date = st.session_state.get("selected_trip_day", result.itinerary[0].date)
    day = next(
        (item for item in result.itinerary if item.date == selected_date),
        result.itinerary[0],
    )
    markers = []
    seen = set()
    number = 0
    for activity in day.activities:
        if activity.kind != "visit" or not activity.place_id:
            continue
        number += 1
        if activity.place_id in seen:
            continue
        seen.add(activity.place_id)
        detail = details.get(activity.place_id)
        coordinates = detail.get("coordinates") if detail else None
        if coordinates is None:
            continue
        markers.append({
            "latitude": coordinates["latitude"],
            "longitude": coordinates["longitude"],
            "number": str(number),
            "Место": f"Место {number}. {activity.place_name or detail['name']}",
        })
    if not markers:
        st.info("Для мест этого дня проверенные координаты неизвестны; маркеры не показаны.")
        return
    coordinates = pd.DataFrame(markers)
    map_layers = [
        pdk.Layer(
            "ScatterplotLayer",
            data=coordinates,
            get_position="[longitude, latitude]",
            get_fill_color=[36, 99, 75, 230],
            get_line_color=[255, 255, 255, 255],
            get_radius=115,
            radius_min_pixels=10,
            radius_max_pixels=15,
            line_width_min_pixels=2,
            pickable=True,
        ),
        pdk.Layer(
            "TextLayer",
            data=coordinates,
            get_position="[longitude, latitude]",
            get_text="number",
            get_size=13,
            get_color=[255, 255, 255, 255],
            get_text_anchor='"middle"',
            get_alignment_baseline='"center"',
            pickable=False,
        ),
    ]
    st.pydeck_chart(
        pdk.Deck(
            layers=map_layers,
            map_style=pdk.map_styles.LIGHT,
            initial_view_state=pdk.ViewState(
                latitude=float(coordinates["latitude"].mean()),
                longitude=float(coordinates["longitude"].mean()),
                zoom=11,
                pitch=0,
            ),
            tooltip={"text": "{Место}"},
        ),
        height=270,
        width="stretch",
    )
    for marker in markers:
        st.caption(marker["Место"])


def _render_budget(
    result: TripResult,
    container,
    sources: dict[str, Source],
    activities: dict[str, str],
) -> None:
    with container:
        st.subheader("Бюджет поездки")
        if result.budget is None:
            st.info("Расходы не рассчитаны для этого результата.")
            return
        budget = result.budget
        st.caption(f"Лимит на всю поездку: {_money(budget.limit_kzt)} KZT")
        st.metric("Известная часть", f"{_money(budget.known_subtotal_kzt)} KZT")
        if budget.known_subtotal_kzt == 0 and budget.unknown_cost_item_ids:
            st.caption(ZERO_KNOWN_PART_NOTE.capitalize() + ".")
        if budget.total_estimate_kzt is None:
            st.markdown("**Полный итог неизвестен**")
        else:
            st.metric("Полная оценка", f"{_money(budget.total_estimate_kzt)} KZT")
        st.write(f"Статус бюджета: {BUDGET_LABELS[budget.budget_status]}")
        st.write(
            "Остаток: "
            + (
                f"{_money(budget.remaining_kzt)} KZT"
                if budget.remaining_kzt is not None
                else "неизвестен"
            )
        )

        for category in ("entry", "food", "transport"):
            items = [item for item in budget.items if item.category == category]
            with st.expander(f"{CATEGORY_LABELS[category]} · {len(items)} позиций", expanded=True):
                if not items:
                    st.write("Позиции этой категории не указаны.")
                    continue
                known = sum(item.amount_kzt for item in items if item.amount_kzt is not None)
                unknown_count = sum(item.amount_kzt is None for item in items)
                st.caption(f"Известная часть: {_money(known)} KZT")
                if unknown_count:
                    st.caption(f"Ещё неизвестно позиций: {unknown_count}")
                for item in items:
                    if item.activity_id:
                        owner = activities.get(item.activity_id, "активность не найдена")
                        if category == "food" and any(
                            issue.code == "MISSING_DAILY_MEAL"
                            and issue.activity_id == item.activity_id
                            and issue.date == item.date
                            for issue in budget.issues
                        ):
                            owner = "питание за день (не стоимость посещения)"
                    elif item.from_activity_id and item.to_activity_id:
                        owner = (
                            f"{activities.get(item.from_activity_id, 'активность не найдена')} → "
                            f"{activities.get(item.to_activity_id, 'активность не найдена')}"
                        )
                    else:
                        owner = "позиция дня"
                    amount = (
                        f"{_money(item.amount_kzt)} KZT"
                        if item.amount_kzt is not None
                        else "неизвестна"
                    )
                    st.markdown(
                        f"**{item.date.isoformat()} · {owner}**  \n"
                        f"{amount} · {COST_KIND_LABELS[item.kind]} · количество {item.quantity}"
                    )
                    if item.assumption:
                        st.caption(f"Основание: {item.assumption}")
                    if item.kind == "published_price":
                        for source_id in item.source_ids:
                            source = sources.get(source_id)
                            if source:
                                _published_price_basis(item, source)
                                published = (
                                    source.published_at.date().isoformat()
                                    if source.published_at
                                    else "не указана"
                                )
                                valid_until = (
                                    source.valid_until.date().isoformat()
                                    if source.valid_until
                                    else "не указан"
                                )
                                st.caption(
                                    f"Дата публикации: {published} · "
                                    f"срок действия цены: {valid_until}"
                                )
                    _source_links(item.source_ids, sources)
        if budget.issues:
            with st.expander("Замечания к расчёту расходов"):
                for issue in budget.issues:
                    st.write(_issue_text(issue, activities))


def render_trip_result(
    result: TripResult,
    *,
    route_container,
    map_container,
    budget_container,
    test_fixture: bool = False,
) -> None:
    """Display contract statuses, a selected day, real map points and budget items."""
    details, detail_warning = _load_place_details(result) if result.itinerary else ({}, None)
    sources = {source.source_id: source for source in result.sources}
    activities = _activity_names(result)
    _render_route(result, route_container, details, detail_warning, sources, test_fixture)
    with map_container:
        _render_map(result, details)
    _render_budget(result, budget_container, sources, activities)
    with route_container:
        with st.expander("Техническая диагностика — TripResult JSON"):
            st.json(result.model_dump(mode="json"), expanded=True)
