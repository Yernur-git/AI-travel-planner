"""Render a validated trip result and optional, version-matched place details."""

import html

import pandas as pd
import pydeck as pdk
import streamlit as st

from src.catalog.details import PlaceDetailsError, get_place_details
from src.contracts.models import CostItem, Issue, Source, TripResult
from src.routing.models import RoutingResult
from src.ui.routing import (
    legs_before,
    legs_for_day,
    mode_label,
    render_leg,
    render_logistics_summary,
    stop_names,
)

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
    "UNKNOWN_ROUTING": "Дорожная оценка перехода неизвестна; причина указана у перехода.",
}
ROUTING_ISSUE_MESSAGES = {
    "INSUFFICIENT_TRANSFER_TIME": (
        "Окна в расписании меньше, чем нужно по дорожной оценке с резервом."
    ),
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
DEMO_LABEL = "Демонстрационные данные — не ответ Gemini"
MODE_LABELS = {"ai": "AI", "baseline": "базовый алгоритм", "demo": "демонстрационные данные"}
ZERO_KNOWN_PART_NOTE = "это только известная часть, а не бесплатная поездка"
UNKNOWN_ISSUE_MESSAGE = "Проверка обнаружила замечание; подробности доступны в диагностике."
UNKNOWN_WARNING_MESSAGE = "Есть предупреждение; подробности доступны в диагностике."
UNKNOWN_ERROR_MESSAGE = "Не удалось обработать результат; подробности доступны в диагностике."


MONTHS_GENITIVE = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


def _money(amount) -> str:
    from decimal import Decimal
    value = Decimal(amount)
    return format(value, ",.0f" if value == value.to_integral() else ",.2f").replace(",", " ").replace(".", ",")


def date_range_label(start, end) -> str:
    """«8–10 декабря 2026» / «30 ноября — 2 декабря 2026» / «8 декабря 2026»."""
    if start == end:
        return f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
    first = f"{start.day} {MONTHS_GENITIVE[start.month - 1]}"
    if start.year != end.year:
        first += f" {start.year}"
    return f"{first} — {end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"


def _day_tab_label(index: int, value) -> str:
    return f"День {index + 1} · {value.day} {MONTHS_GENITIVE[value.month - 1][:3]}"


def _source_line(source: dict | Source, seen_urls: set[str] | None = None) -> None:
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
    if seen_urls is not None:
        if url in seen_urls:
            return
        seen_urls.add(url)
    st.markdown(f"[{title}]({url}) — {publisher}; просмотрено {checked_at}")


def _source_links(
    source_ids: list[str],
    sources: dict[str, Source],
    seen_urls: set[str] | None = None,
) -> None:
    for source_id in dict.fromkeys(source_ids):
        source = sources.get(source_id)
        if source is not None:
            _source_line(source, seen_urls)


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


def _issue_text(issue: Issue, activities: dict[str, str], routing: bool = False) -> str:
    context = []
    if issue.date is not None:
        context.append(issue.date.isoformat())
    if issue.activity_id:
        context.append(activities.get(issue.activity_id, "активность не найдена"))
    prefix = f"{' · '.join(context)}: " if context else ""
    message = (ROUTING_ISSUE_MESSAGES.get(issue.code) if routing else None) or ISSUE_MESSAGES.get(
        issue.code, UNKNOWN_ISSUE_MESSAGE
    )
    return f"{prefix}{message}"


def _activity_cost_items(activity_id: str, result: TripResult) -> list[CostItem]:
    if result.budget is None:
        return []
    missing_meal_anchors = {
        (issue.date, issue.activity_id)
        for issue in result.budget.issues
        if issue.code == "MISSING_DAILY_MEAL"
    }
    return [
        item
        for item in result.budget.items
        if item.activity_id == activity_id
        and not (
            item.category == "food"
            and (item.date, item.activity_id) in missing_meal_anchors
        )
    ]


def _render_activity_cost_summary(
    activity_id: str,
    result: TripResult,
) -> list[CostItem]:
    items = _activity_cost_items(activity_id, result)
    for item in items:
        amount = (
            f"{_money(item.amount_kzt)} KZT"
            if item.amount_kzt is not None
            else "неизвестна"
        )
        st.markdown(
            f"{CATEGORY_LABELS[item.category]}: {amount}"
        )
        st.caption(COST_KIND_LABELS[item.kind])

    return items


def _render_activity_cost_details(
    items: list[CostItem],
    sources: dict[str, Source],
    seen_urls: set[str],
) -> None:
    for item in items:
        amount = (
            f"{_money(item.amount_kzt)} KZT"
            if item.amount_kzt is not None
            else "неизвестна"
        )
        st.markdown(
            f"**{CATEGORY_LABELS[item.category]} · {amount} · "
            f"{COST_KIND_LABELS[item.kind]}**"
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
        _source_links(item.source_ids, sources, seen_urls)


def _render_photo(detail: dict) -> dict | None:
    """Show an attributed photo; a photo that fails to load leaves no frame and no broken icon.

    The image has an empty alt and no fixed height, so browsers draw nothing when the load
    fails. The description for assistive technology sits on the figure.
    """
    photo = detail.get("photo")
    if not photo or not photo.get("attribution"):
        return None
    url = str(photo["url"])
    if not url.startswith("https://"):
        return None
    st.html(
        f'<figure class="place-photo" role="img" aria-label="{html.escape(photo["alt"], quote=True)}">'
        f'<img src="{html.escape(url, quote=True)}" alt="" loading="lazy" decoding="async" '
        'referrerpolicy="no-referrer"></figure>'
    )
    return photo


def _render_photo_credit(photo: dict) -> None:
    author = photo.get("author") or photo["attribution"]
    st.caption(f"Фото: {author}")


def _render_photo_details(photo: dict, seen_urls: set[str]) -> None:
    page_url = photo["page_url"]
    license_url = photo["license_url"]
    author_url = photo.get("author_url")
    links = [f"[Страница фото]({page_url})"]
    seen_urls.add(page_url)
    if author_url:
        links.append(f"[Автор]({author_url})")
        seen_urls.add(author_url)
    links.append(f"[{photo['license']}]({license_url})")
    seen_urls.add(license_url)
    st.markdown(" · ".join(links))
    if photo.get("changes"):
        st.caption(f"Изменения изображения: {photo['changes']}")
    if photo.get("usage_requirements"):
        st.caption(f"Условия использования: {photo['usage_requirements']}")


def _render_place_references(
    detail: dict,
    detail_sources: dict[str, dict],
    seen_urls: set[str],
) -> None:
    website = detail.get("official_website")
    if website and website["url"] not in seen_urls:
        st.markdown(f"[Официальный сайт места]({website['url']})")
        seen_urls.add(website["url"])
    for account in detail.get("social_links", []):
        if account["url"] in seen_urls:
            continue
        st.markdown(
            f"[Аккаунт {account['platform']} (содержимое не проверено)]({account['url']})"
        )
        seen_urls.add(account["url"])
    for review in detail.get("reviews", []):
        if review["url"] in seen_urls:
            continue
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
        seen_urls.add(review["url"])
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
        if source and source["url"] not in seen_urls:
            _source_line(source, seen_urls)


def _render_place_card(
    activity,
    card_number: int | None,
    card_index: int,
    result: TripResult,
    details: dict[str, dict | None],
    sources: dict[str, Source],
    seen_urls: set[str],
    is_last: bool = False,
) -> None:
    detail = details.get(activity.place_id) if activity.place_id else None
    detail = detail or {}
    title = activity.place_name or detail.get("name") or KIND_LABELS[activity.kind]
    detail_sources = _detail_sources(detail)
    key = f"place-card-{card_index}" + ("-last" if is_last else "")
    with st.container(key=key):
        label = f"Место {card_number}" if card_number is not None else KIND_LABELS[activity.kind]
        # The time sits in the left rail of the card and stays small: the place name leads.
        st.caption(f"{activity.start_time}–{activity.end_time}")
        photo = _render_photo(detail)
        st.caption(f"{label} · {KIND_LABELS[activity.kind]}")
        st.subheader(title)
        if photo is not None:
            _render_photo_credit(photo)
        if detail.get("description"):
            st.write(detail["description"])
        if detail.get("address"):
            st.write(f"**Адрес:** {detail['address']}")
        for note in detail.get("notes", []):
            st.info(note)
        cost_items = _render_activity_cost_summary(activity.activity_id, result)
        if activity.address and not detail.get("address"):
            st.write(f"**Адрес:** {activity.address}")
        for item in cost_items:
            if item.assumption:
                st.caption(item.assumption)
        if activity.kind == "meal":
            _source_links([sid for item in cost_items for sid in item.source_ids], sources, seen_urls)
        with st.expander("Почему выбрано, источники и подробности", expanded=False):
            st.write(f"**Почему выбрано:** {activity.reason}")
            if detail.get("highlights"):
                st.markdown("**Что посмотреть**")
                for highlight in detail["highlights"]:
                    st.markdown(f"- {highlight}")
            if photo is not None:
                _render_photo_details(photo, seen_urls)
            _render_activity_cost_details(cost_items, sources, seen_urls)
            _source_links(activity.source_ids, sources, seen_urls)
            if detail:
                _render_place_references(detail, detail_sources, seen_urls)
            elif not activity.source_ids:
                st.caption("Источники не указаны.")


def _render_transfers(
    day,
    activities: dict[str, str],
    after_activity_id: str | None = None,
    skip: set[int] | None = None,
) -> set[int]:
    """Render known transfers; with after_activity_id only those leaving that activity."""
    shown: set[int] = set()
    for index, transfer in enumerate(day.transfers):
        if skip is not None and index in skip:
            continue
        if after_activity_id is not None and transfer.from_activity_id != after_activity_id:
            continue
        duration = (
            f"{transfer.duration_minutes} мин"
            if transfer.duration_minutes is not None
            else "время неизвестно"
        )
        with st.container(key=f"walk-{day.date.isoformat()}-{index}"):
            st.caption(
                f"Переход: {activities.get(transfer.from_activity_id, 'активность не найдена')} → "
                f"{activities.get(transfer.to_activity_id, 'активность не найдена')} · {duration}"
            )
        shown.add(index)
    return shown


def _render_route(
    result: TripResult,
    container,
    details: dict[str, dict | None],
    detail_warning: str | None,
    sources: dict[str, Source],
    test_fixture: bool,
    routing: RoutingResult | None = None,
) -> None:
    activity_names = _activity_names(result)
    with container:
        if test_fixture:
            st.warning("ТЕСТОВЫЙ ПРИМЕР: синтетические данные только для проверки отображения.")
        if result.metadata.mode == "demo":
            st.warning(DEMO_LABEL)
        # One status summary: the heading and one line with what matters. The rest is in the expander.
        st.subheader(STATUS_LABELS[result.status])
        if result.status in {"invalid_request", "service_error"} and result.errors:
            st.error(ERROR_MESSAGES.get(result.errors[0].code, UNKNOWN_ERROR_MESSAGE))
        elif result.status == "partial":
            st.warning(
                "Неизвестные часы, переходы и расходы не подтверждены; "
                "соответствие бюджету не гарантируется."
            )
        else:
            if result.status == "ok" and result.budget and any(
                item.kind == "editorial_estimate" and item.amount_kzt > 0
                for item in result.budget.items
            ):
                st.write("Расписание проверено; бюджет содержит плановые оценки, "
                         "не подтверждённую полную стоимость.")
            else:
                st.write(result.message)
        if result.status in {"infeasible", "invalid_request", "service_error"}:
            st.info("Маршрут не сформирован.")
        for error in result.errors:
            if result.status not in {"invalid_request", "service_error"}:
                st.error(ERROR_MESSAGES.get(error.code, UNKNOWN_ERROR_MESSAGE))
        if detail_warning:
            st.warning(detail_warning)
        with st.expander("Ограничения и подробности проверки", expanded=False):
            st.caption(
                f"Режим: {MODE_LABELS[result.metadata.mode]}"
                + (
                    f" · попыток генерации: {result.metadata.attempts}"
                    if result.metadata.mode == "ai"
                    else ""
                )
            )
            if result.status == "partial":
                st.write(result.message)
            for warning in result.warnings:
                st.warning(NOTICE_MESSAGES.get(warning.code, UNKNOWN_WARNING_MESSAGE))
            if not detail_warning and any(value is None for value in details.values()):
                st.caption("Для некоторых мест в справочнике нет дополнительных сведений.")

        if result.budget is not None:
            with st.container(key="mobile-budget-summary"):
                _render_budget_summary(result)

        if result.request is not None:
            st.caption(
                f"{_money(result.request.budget_kzt)} KZT на всю поездку · "
                f"{', '.join(INTEREST_LABELS[interest] for interest in result.request.interests)}"
                + (f" · {mode_label(routing.travel_mode)}" if routing is not None else "")
            )

        if result.itinerary:
            dates = [day.date for day in result.itinerary]
            selected_date = st.radio(
                "День маршрута",
                options=dates,
                format_func=lambda value: _day_tab_label(dates.index(value), value),
                horizontal=True,
                key="selected_trip_day",
                label_visibility="collapsed",
            )
            day = next(item for item in result.itinerary if item.date == selected_date)
            day_has_estimates = result.budget and any(
                item.date == day.date and item.kind == "editorial_estimate" and item.amount_kzt > 0
                for item in result.budget.items
            )
            day_amount_label = "Плановая сумма дня" if day_has_estimates else "Известные расходы дня"
            known_part = f"{day_amount_label}: {_money(day.known_subtotal_kzt)} KZT"
            if day.known_subtotal_kzt == 0:
                known_part += f" · {ZERO_KNOWN_PART_NOTE}"
            estimate = (
                f"оценка дня: {_money(day.total_estimate_kzt)} KZT"
                if day.total_estimate_kzt is not None
                else "полная сумма дня неизвестна"
            )
            day_line = f"{known_part} · {estimate}"
            if result.schedule_check:
                day_line += f" · Проверка расписания: {SCHEDULE_LABELS[result.schedule_check.status]}"
            st.caption(day_line)
            if routing is not None:
                render_logistics_summary(routing)
                day_legs = legs_for_day(routing, day)
                names = stop_names(result)
                shown_legs: set[int] = set()
            card_number = 0
            shown_transfers: set[int] = set()
            last_index = len(day.activities) - 1
            for card_index, activity in enumerate(day.activities):
                if activity.kind == "visit" and activity.place_id:
                    card_number += 1
                card_seen_urls: set[str] = set()
                _render_place_card(
                    activity,
                    card_number if activity.kind == "visit" and activity.place_id else None,
                    card_index,
                    result,
                    details,
                    sources,
                    card_seen_urls,
                    is_last=card_index == last_index,
                )
                if routing is not None:
                    # Routing time comes only from saved legs, never from old transfers.
                    if card_index < last_index:
                        for leg in legs_before(day_legs, day.activities[card_index + 1].activity_id):
                            render_leg(leg, names)
                            shown_legs.add(id(leg))
                    continue
                shown_transfers.update(
                    _render_transfers(day, activity_names, after_activity_id=activity.activity_id)
                )
            if routing is not None:
                for leg in day_legs:
                    if id(leg) not in shown_legs:
                        render_leg(leg, names)
            else:
                _render_transfers(day, activity_names, skip=shown_transfers)
            if result.schedule_check and result.schedule_check.issues:
                with st.expander("Замечания проверки расписания"):
                    for issue in result.schedule_check.issues:
                        st.write(_issue_text(issue, activity_names, routing is not None))


def _render_map_content(
    result: TripResult,
    details: dict[str, dict | None],
    chart_key: str,
) -> None:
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
        if activity.kind not in {"visit", "meal"} or not activity.place_id:
            continue
        number += 1
        if activity.place_id in seen:
            continue
        seen.add(activity.place_id)
        detail = details.get(activity.place_id)
        coordinates = activity.coordinates.model_dump() if activity.coordinates else (detail.get("coordinates") if detail else None)
        if coordinates is None:
            continue
        markers.append({
            "latitude": coordinates["latitude"],
            "longitude": coordinates["longitude"],
            "number": str(number),
            "Место": f"{KIND_LABELS[activity.kind]} {number}. {activity.place_name or (detail or {}).get('name', '')}",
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
            get_fill_color=[36, 99, 75, 235],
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
        key=chart_key,
    )
    for marker in markers:
        st.caption(marker["Место"])
    center_lat = float(coordinates["latitude"].mean())
    center_lon = float(coordinates["longitude"].mean())
    st.markdown(
        f"[Открыть район на OpenStreetMap ↗]"
        f"(https://www.openstreetmap.org/?mlat={center_lat:.5f}&mlon={center_lon:.5f}"
        f"#map=13/{center_lat:.5f}/{center_lon:.5f})"
    )


def _render_map(result: TripResult, details: dict[str, dict | None]) -> None:
    st.subheader("Всё рядом")
    st.caption("Только доступные координаты из каталога · линия пути не моделируется.")
    with st.container(key="desktop-map-content"):
        _render_map_content(result, details, "desktop-trip-map")
    with st.container(key="mobile-map-content"):
        with st.expander("Карта · только известные координаты", expanded=False):
            _render_map_content(result, details, "mobile-trip-map")


def _render_budget_summary(result: TripResult) -> None:
    budget = result.budget
    if budget is None:
        return
    st.markdown("**Бюджет поездки**")
    st.metric("Плановая оценка" if budget.total_estimate_kzt is not None else "Известная часть",
              f"{_money(budget.known_subtotal_kzt)} KZT")
    st.caption(
        f"Лимит {_money(budget.limit_kzt)} KZT · "
        + (
            f"плановая оценка {_money(budget.total_estimate_kzt)} KZT"
            if budget.total_estimate_kzt is not None
            else "полный итог неизвестен"
        )
    )
    if budget.remaining_kzt is not None:
        st.caption(f"Расчётный остаток: {_money(budget.remaining_kzt)} KZT · "
                   "не гарантированная сумма после поездки")
    if budget.known_subtotal_kzt == 0 and budget.unknown_cost_item_ids:
        st.caption(ZERO_KNOWN_PART_NOTE.capitalize() + ".")
    for category in ("entry", "food", "transport"):
        items = [item for item in budget.items if item.category == category]
        if not items:
            st.caption(f"{CATEGORY_LABELS[category]}: не указано")
            continue
        known_items = [item.amount_kzt for item in items if item.amount_kzt is not None]
        known = sum(known_items)
        unknown = sum(item.amount_kzt is None for item in items)
        amount = f"{_money(known)} KZT" if known_items else "неизвестно"
        if unknown:
            amount = (
                f"{amount} · неизвестных позиций: {unknown}"
                if known_items
                else f"сумма неизвестна · позиций: {unknown}"
            )
        st.caption(f"{CATEGORY_LABELS[category]}: {amount}")


def _render_day_budget(result: TripResult) -> None:
    """Compact "Бюджет дня" block built only from calculated BudgetSummary items."""
    budget = result.budget
    if budget is None or not result.itinerary:
        return
    selected = st.session_state.get("selected_trip_day", result.itinerary[0].date)
    day = next((item for item in result.itinerary if item.date == selected), result.itinerary[0])
    items = [item for item in budget.items if item.date == day.date]
    rows = []
    for category in ("entry", "food", "transport"):
        category_items = [item for item in items if item.category == category]
        known = [item.amount_kzt for item in category_items if item.amount_kzt is not None]
        if known:
            value = f"{_money(sum(known))} ₸"
            if any(item.amount_kzt is None for item in category_items):
                value += " + неизвестно"
        elif category_items:
            value = "неизвестно"
        else:
            value = "не указано"
        rows.append(
            f'<div class="day-budget-row"><span>{html.escape(CATEGORY_LABELS[category])}</span>'
            f"<b>{html.escape(value)}</b></div>"
        )
    nothing_known = day.known_subtotal_kzt == 0 and any(item.amount_kzt is None for item in items)
    total_html = (
        '<span class="unknown">—</span>'
        if nothing_known
        else f"{_money(day.known_subtotal_kzt)}<small> ₸</small>"
    )
    meta = (
        "Известных цен на этот день нет — это не бесплатный день."
        if nothing_known
        else f"{_money(day.known_subtotal_kzt)} ₸ из {_money(budget.limit_kzt)} ₸ "
        "на всю поездку · известная часть дня"
    )
    share = min(day.known_subtotal_kzt / budget.limit_kzt * 100, 100) if budget.limit_kzt else 0
    badge = "" if day.total_estimate_kzt is not None else '<span class="day-budget-badge">Итог неизвестен</span>'
    note = (
        ""
        if nothing_known
        else "Это известная часть: цены неизвестных позиций не включены, "
        "поэтому дневной итог и остаток не называются."
        if day.total_estimate_kzt is None
        else "Плановая оценка по опубликованным ценам и редакционным ориентирам; "
        "фактическая стоимость может отличаться."
    )
    st.html(
        '<div class="day-budget">'
        f'<div class="day-budget-head"><h4>Бюджет дня</h4>{badge}</div>'
        '<div class="day-budget-label">Известная часть дня</div>'
        f'<div class="day-budget-total">{total_html}</div>'
        f'{"".join(rows)}'
        f'<div class="day-budget-bar"><i style="width:{share:.1f}%"></i></div>'
        f'<div class="day-budget-meta">{html.escape(meta)}</div>'
        + (f'<div class="day-budget-note">{html.escape(note)}</div>' if note else "")
        + "</div>"
    )


def _render_budget(
    result: TripResult,
    container,
    sources: dict[str, Source],
    activities: dict[str, str],
) -> None:
    with container:
        _render_day_budget(result)
        st.subheader("Бюджет поездки")
        if result.budget is None:
            st.info("Расходы не рассчитаны для этого результата.")
            return
        budget = result.budget
        st.caption(f"Лимит на всю поездку: {_money(budget.limit_kzt)} KZT")
        primary_label = (
            "Плановая оценка"
            if budget.total_estimate_kzt is not None
            else "Известная часть"
        )
        primary_amount = (
            budget.total_estimate_kzt
            if budget.total_estimate_kzt is not None
            else budget.known_subtotal_kzt
        )
        st.metric(primary_label, f"{_money(primary_amount)} KZT")
        published = sum(i.amount_kzt for i in budget.items if i.kind == "published_price")
        estimated = sum(i.amount_kzt for i in budget.items if i.kind == "editorial_estimate")
        st.caption(f"Опубликованные цены: {_money(published)} KZT")
        st.caption(f"Обоснованные оценки: {_money(estimated)} KZT")
        st.caption(f"Не учтено: {len(budget.unknown_cost_item_ids)} позиций; их сумма неизвестна."
                   if budget.unknown_cost_item_ids else "Неизвестных позиций в запланированных расходах нет.")
        if any(i.category == "food" and i.kind == "editorial_estimate" for i in budget.items):
            st.caption("Цена еды в зале и возможные доплаты сверх ориентира не подтверждены; "
                       "их разница с оценкой неизвестна. Уточните перед заказом.")
        if budget.known_subtotal_kzt == 0 and budget.unknown_cost_item_ids:
            st.caption(ZERO_KNOWN_PART_NOTE.capitalize() + ".")
        if budget.total_estimate_kzt is None:
            st.markdown("**Полный итог неизвестен**")
            st.caption("Статус бюджета: неизвестно · остаток неизвестен")
        else:
            remaining = (
                f"{_money(budget.remaining_kzt)} KZT"
                if budget.remaining_kzt is not None
                else "неизвестен"
            )
            st.caption(
                f"Статус бюджета: {BUDGET_LABELS[budget.budget_status]} · "
                f"Расчётный остаток: {remaining}"
            )
            st.caption("Плановая оценка и расчётный остаток не гарантируют фактическую "
                       "стоимость и сумму после поездки.")
            st.progress(
                int(min(budget.total_estimate_kzt * 100 // budget.limit_kzt, 100)),
                text="Доля лимита на всю поездку",
            )

        for category in ("entry", "food", "transport"):
            items = [item for item in budget.items if item.category == category]
            known_items = [item.amount_kzt for item in items if item.amount_kzt is not None]
            unknown_count = sum(item.amount_kzt is None for item in items)
            if known_items:
                category_amount = f"{_money(sum(known_items))} KZT"
                if unknown_count:
                    category_amount += f" · ещё неизвестно: {unknown_count}"
            elif unknown_count:
                category_amount = f"Сумма неизвестна · позиций: {unknown_count}"
            else:
                category_amount = "Не указано"
            label_column, amount_column = st.columns([1, 2.3], gap="small")
            with label_column:
                st.markdown(CATEGORY_LABELS[category])
            with amount_column:
                st.markdown(f"**{category_amount}**")
            with st.expander(f"{CATEGORY_LABELS[category]} · {len(items)} позиций", expanded=False):
                if not items:
                    st.write("Позиции этой категории не указаны.")
                    continue
                known = sum(item.amount_kzt for item in items if item.amount_kzt is not None)
                unknown_count = sum(item.amount_kzt is None for item in items)
                st.caption(f"Известная часть: {_money(known)} KZT")
                if unknown_count:
                    st.caption(f"Ещё неизвестно позиций: {unknown_count}")
                for item in items:
                    expense_seen_urls: set[str] = set()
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
                    _source_links(item.source_ids, sources, expense_seen_urls)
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
    routing: RoutingResult | None = None,
) -> None:
    """Display contract statuses, a selected day, real map points and budget items.

    `routing` is the saved routing-v1 envelope; its `.result` must be `result`.
    Rendering it performs no service or network calls.
    """
    details, detail_warning = _load_place_details(result) if result.itinerary else ({}, None)
    sources = {source.source_id: source for source in result.sources}
    activities = _activity_names(result)
    _render_route(
        result,
        route_container,
        details,
        detail_warning,
        sources,
        test_fixture,
        routing,
    )
    with map_container:
        _render_map(result, details)
    _render_budget(result, budget_container, sources, activities)
    with route_container:
        with st.expander("Техническая диагностика — TripResult JSON"):
            st.json(result.model_dump(mode="json"), expanded=True)
        if routing is not None:
            with st.expander("Техническая диагностика — логистика routing-v1"):
                st.json(
                    {
                        "schema_version": routing.schema_version,
                        "travel_mode": routing.travel_mode,
                        "routing_requests": routing.routing_requests,
                        "legs": [leg.model_dump(mode="json") for leg in routing.legs],
                    },
                    expanded=False,
                )
