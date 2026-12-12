"""Display saved routing-v1 legs. Pure rendering: no I/O and no service calls.

Every number shown here is read from the saved RoutingLeg. Old TripResult
transfers are never used for routing time, and nothing is recomputed from the
rounded distance shown to the visitor.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from src.routing.models import RoutingLeg, RoutingResult

ALMATY = ZoneInfo("Asia/Almaty")
TRAVEL_MODE_LABELS = {
    "walking": "Пешком",
    "cycling": "Велосипед",
    "car": "Машина",
    "taxi": "Такси",
}
UNKNOWN_REASON_MESSAGES = {
    "MISSING_KEY": "дорожные оценки не настроены",
    "ACCESS_DENIED": "сервис маршрутов отклонил доступ",
    "QUOTA_EXCEEDED": "исчерпан лимит сервиса маршрутов",
    "REQUEST_LIMIT": "достигнут локальный предел запросов для одного плана",
    "NO_ROUTE": "участок не получен: сервис не нашёл маршрут для этого способа",
    "ROUTE_REJECTED": "участок не получен: сервис отклонил запрос",
    "POINT_NOT_FOUND": (
        "сервис не нашёл точку места на дорожной сети для выбранного способа "
        "в радиусе 100 м"
    ),
    "HTTP_NOT_FOUND": (
        "сервис ответил «не найдено» без уточняющего кода; это не доказывает, "
        "что дороги нет"
    ),
    "TIMEOUT": "ошибка сети: сервис не ответил вовремя",
    "NETWORK_ERROR": "ошибка сети",
    "INVALID_RESPONSE": "ответ сервиса не прошёл проверку",
    "API_ERROR": "ошибка сервиса маршрутов",
    "MISSING_COORDINATES": "нет координат одного из мест",
}
UNKNOWN_REASON_FALLBACK = "дорожная оценка не получена"
BRIDGE_NOTE = "Путь через промежуточные остановки не проверен"
ESTIMATE_SCOPE = (
    "Пробки, час пик и различия будней и выходных не учтены. "
    "Такси — только оценка движения автомобиля, без подачи машины и цены. "
    "Автобусы, ожидания и пересадки не рассчитаны."
)
OSM_COPYRIGHT_URL = "https://www.openstreetmap.org/copyright"
CC_BY_SA_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
KIND_NAMES = {"visit": "Место не указано", "meal": "Приём пищи", "break": "Перерыв"}
_MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)


def mode_label(mode: str) -> str:
    return TRAVEL_MODE_LABELS.get(mode, "способ не указан")


def format_distance(meters: float | None) -> str:
    if meters is None:
        return "расстояние неизвестно"
    if meters < 1000:
        return f"{round(meters)} м"
    return f"{meters / 1000:.1f} км".replace(".", ",")


def format_moment(value: datetime | None) -> str:
    if value is None:
        return "неизвестно"
    local = value.astimezone(ALMATY)
    # Non-breaking spaces keep a date and time on one line on mobile.
    return f"{local.day}\u00a0{_MONTHS[local.month - 1]},\u00a0{local:%H:%M}"


def unknown_reason_text(leg: RoutingLeg) -> str:
    text = UNKNOWN_REASON_MESSAGES.get(leg.unknown_reason, UNKNOWN_REASON_FALLBACK)
    codes = []
    if leg.http_status is not None:
        codes.append(f"HTTP {leg.http_status}")
    if leg.provider_error_code is not None:
        codes.append(f"код ORS {leg.provider_error_code}")
    return text + (f" ({' · '.join(codes)})" if codes else "")


def stop_names(result) -> dict[tuple, str]:
    return {
        (day.date, activity.activity_id): activity.place_name or KIND_NAMES[activity.kind]
        for day in result.itinerary or []
        for activity in day.activities
    }


def legs_for_day(routing: RoutingResult, day) -> list[RoutingLeg]:
    """Legs of one day, linked by date and activity ids, never by card position."""
    ids = {activity.activity_id for activity in day.activities}
    return [
        leg for leg in routing.legs
        if leg.date == day.date and leg.from_activity_id in ids and leg.to_activity_id in ids
    ]


def legs_before(legs: list[RoutingLeg], activity_id: str) -> list[RoutingLeg]:
    """Legs arriving at this activity: the adjacent one first, then lower bounds."""
    arriving = [leg for leg in legs if leg.to_activity_id == activity_id]
    return sorted(arriving, key=lambda leg: bool(leg.via_activity_ids))


def render_leg(leg: RoutingLeg, names: dict[tuple, str]) -> None:
    from_name = names.get((leg.date, leg.from_activity_id), "активность не найдена")
    to_name = names.get((leg.date, leg.to_activity_id), "активность не найдена")
    key = f"route-leg-{leg.date.isoformat()}-{leg.from_activity_id}-{leg.to_activity_id}"
    bridge = bool(leg.via_activity_ids)
    with st.container(key=key + ("-bridge" if bridge else "")):
        prefix = "Нижняя граница между известными местами · " if bridge else ""
        if leg.unknown_reason is None:
            st.markdown(
                f"**{prefix}{mode_label(leg.travel_mode)} · {format_distance(leg.distance_m)} · "
                f"{leg.duration_minutes} мин в пути + резерв {leg.buffer_minutes} мин = "
                f"{leg.required_minutes} мин**"
            )
        else:
            st.markdown(
                f"**{prefix}{mode_label(leg.travel_mode)} · расстояние и время неизвестны**"
            )
        st.caption(f"{from_name} → {to_name}")
        if bridge:
            st.caption(
                f"{BRIDGE_NOTE}. Время промежуточных остановок вычтено из окна"
                + ("; прибытие ниже — самая ранняя оценка без остановок."
                   if leg.unknown_reason is None else ".")
            )
        if leg.unknown_reason is None:
            st.caption(
                f"Отправление {format_moment(leg.departure_at)} · прибытие ≈\u00a0"
                f"{format_moment(leg.arrival_at)} · с резервом ≈\u00a0{format_moment(leg.ready_at)}. "
                "Это оценка, а не гарантированное прибытие."
            )
            window = f"Окно в расписании: {leg.available_minutes} мин"
            if leg.required_minutes is not None and leg.required_minutes > leg.available_minutes:
                window += f" — меньше нужных {leg.required_minutes} мин"
            st.caption(window)
        else:
            st.caption(f"Причина: {unknown_reason_text(leg)}.")
            st.caption(
                f"Отправление {format_moment(leg.departure_at)} · прибытие неизвестно · "
                f"окно в расписании: {leg.available_minutes} мин"
            )


def render_logistics_summary(routing: RoutingResult) -> None:
    """Mode, visible limits and attribution for the saved routing envelope."""
    with st.container(key="route-logistics"):
        st.markdown(f"**Передвижение: {mode_label(routing.travel_mode)}** · дорожные оценки openrouteservice")
        st.caption(ESTIMATE_SCOPE)
        source_url = routing.legs[0].source_url if routing.legs else "https://openrouteservice.org/"
        st.caption(
            f"[© openrouteservice by HeiGIT]({source_url}) · данные "
            f"[OpenStreetMap]({OSM_COPYRIGHT_URL}) · [CC-BY-SA 4.0]({CC_BY_SA_URL})"
        )
        with st.expander("Источник и ограничения логистики", expanded=False):
            st.markdown(f"Источник: [{source_url}]({source_url})")
            for attribution in dict.fromkeys(leg.attribution for leg in routing.legs):
                st.caption(f"Атрибуция: {attribution}")
            # The bridge text repeats the common limitations plus its own note: show both once.
            common = list(dict.fromkeys(l.limitations for l in routing.legs if not l.via_activity_ids))
            for limitation in common:
                st.caption(limitation)
            for limitation in dict.fromkeys(l.limitations for l in routing.legs if l.via_activity_ids):
                extra = next((limitation[len(c):].strip() for c in common if limitation.startswith(c)), None)
                st.caption(f"Для нижней границы: {extra}" if extra else limitation)
            checked = sorted({leg.checked_at for leg in routing.legs if leg.checked_at is not None})
            if checked:
                st.caption(
                    "Дорожные оценки получены: "
                    + ", ".join(dict.fromkeys(format_moment(value) for value in checked))
                    + " (время Алматы)"
                )
            else:
                st.caption("Дата проверки неизвестна: в результате нет полученных дорожных оценок.")
            st.caption(
                "Резерв — редакционное правило: не меньше 5 минут и не меньше 20% времени в пути. "
                "Подъезды, входы и места остановки не проверены; используются координаты мест из каталога."
            )
            st.caption(
                "Стоимость передвижения выбранным способом не рассчитана и показана в бюджете как неизвестная."
            )
            st.caption(
                f"Запросов к сервису маршрутов при составлении: {routing.routing_requests}. "
                "Перерисовка страницы новых запросов не выполняет."
            )
