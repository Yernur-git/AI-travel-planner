from datetime import date

import streamlit as st
from pydantic import ValidationError

from src.contracts.models import SCHEMA_VERSION, TripRequest, TripResult
from src.planner.service import plan_trip
from src.ui.results import date_range_label, render_trip_result
from src.ui.theme import apply_theme

st.set_page_config(page_title="По пути · маршрут по Алматы", page_icon="🌿", layout="wide")
apply_theme()

st.markdown(
    """
    <header class="travel-header">
      <a class="travel-brand" href="#trip-intro" aria-label="По пути — начало страницы">
        <svg viewBox="0 0 30 30" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <path d="M4 24 13 6l5 11 3-6 6 13H4Z"></path>
          <path d="m10 13 3 3 3-3"></path>
        </svg>
        <span>по пути</span>
      </a>
      <span class="travel-header-meta">Планировщик поездки · Алматы</span>
    </header>
    <section class="page-intro" id="trip-intro">
      <h1>Город в вашем ритме</h1>
      <p>Интересные места, маршрут по дням и понятные расходы.</p>
    </section>
    """,
    unsafe_allow_html=True,
)
layout = st.container(key="trip-layout")
with layout:
    form_column, route_column, side_column = st.columns([1, 3.05, 1.25], gap="medium")
form_error = None
submitted = False
trip_result = None
form_error_placeholder = None

with form_column:
    with st.container(border=True, key="form-panel"):
        st.subheader("Ваша поездка")
        interest_labels = {
            "culture": "Культура",
            "history": "История",
            "nature": "Природа",
            "food": "Еда",
            "walking": "Прогулки",
        }
        with st.form("trip_form", border=False):
            date_columns = st.columns(2, gap="small")
            with date_columns[0]:
                start_date = st.date_input(
                    "Дата начала",
                    value=date.today(),
                    key="start_date",
                    format="DD.MM.YYYY",
                )
            with date_columns[1]:
                end_date = st.date_input(
                    "Дата окончания",
                    value=date.today(),
                    key="end_date",
                    format="DD.MM.YYYY",
                )
            budget_kzt = st.number_input(
                "Бюджет на поездку",
                min_value=1,
                value=30000,
                step=1000,
                key="budget_kzt",
                help="На одного путешественника, без жилья и дороги до города. Валюта — KZT.",
            )
            interests = st.multiselect(
                "Что вам интересно?",
                options=list(interest_labels),
                format_func=interest_labels.get,
                default=["walking"],
                key="interests",
            )
            submitted = st.form_submit_button(
                "Составить маршрут",
                type="primary",
                width="stretch",
                disabled=st.session_state.get("planning", False),
                key="submit_trip",
            )
        form_error_placeholder = st.empty()
        st.caption("На одного · без жилья и дороги до Алматы")
        with st.expander("Условия и ограничения планирования", expanded=False):
            st.write(
                "Поддерживается только Алматы. Бюджет относится ко всей поездке одного человека; "
                "в него входят билеты, питание и местный транспорт. Бронирование, оплата, "
                "проживание и дорога до города не входят."
            )
            st.write(
                "Генерация запускается только отправкой формы и может использовать квоту сервиса. "
                "Неизвестные цены и часы остаются неизвестными. Карта показывает координаты из "
                "каталога без выдуманной линии маршрута. Данные снимка и дополнительные описания "
                "не подтверждают расписание на дату поездки."
            )

if submitted:
    st.session_state.pop("trip_result", None)
    st.session_state.pop("test_fixture", None)
    st.session_state.pop("selected_trip_day", None)
    if end_date < start_date:
        form_error = "Дата окончания не может быть раньше даты начала."
    elif (end_date - start_date).days > 2:
        form_error = "Поездка должна длиться от 1 до 3 календарных дней включительно."
    elif not interests:
        form_error = "Выберите хотя бы один интерес."
    else:
        try:
            request = TripRequest(
                schema_version=SCHEMA_VERSION,
                start_date=start_date,
                end_date=end_date,
                budget_kzt=budget_kzt,
                interests=interests,
                city="Almaty",
                currency="KZT",
                travelers=1,
                language="ru",
            )
        except ValidationError:
            form_error = (
                "Параметры не прошли проверку контракта. Проверьте даты, бюджет и интересы."
            )
        else:
            st.session_state["planning"] = True
            try:
                with st.spinner("Составляем маршрут…"):
                    result = plan_trip(request)
            finally:
                st.session_state["planning"] = False
            st.session_state["trip_result"] = result.model_dump(mode="json")

if form_error and form_error_placeholder is not None:
    form_error_placeholder.error(form_error)

if "trip_result" in st.session_state:
    try:
        trip_result = TripResult.model_validate(st.session_state["trip_result"])
    except ValidationError:
        trip_result = None

with route_column:
    if trip_result and trip_result.request:
        request = trip_result.request
        hero_title = "Маршрут по Алматы"
        hero_subtitle = (
            f"{date_range_label(request.start_date, request.end_date)} · "
            f"{request.travelers} путешественник · {request.currency}"
        )
    else:
        hero_title = "План поездки начинается здесь"
        hero_subtitle = "Выберите даты, интересы и бюджет — маршрут появится в этом блоке."
    with st.container(key="destination-hero"):
        st.subheader(hero_title)
        st.write(hero_subtitle)

    route_panel = st.container(key="route-panel")
    if trip_result is None:
        with route_panel:
            if "trip_result" in st.session_state:
                st.error("Результат не соответствует контракту TripResult и не может быть показан.")
            st.info(
                "Укажите даты, бюджет и интересы, затем отправьте форму. "
                "Места и проверенные сведения появятся после планирования."
            )

with side_column:
    map_panel = st.container(border=True, key="map-panel")
    budget_panel = st.container(border=True, key="budget-panel")
    if trip_result is None:
        with map_panel:
            st.subheader("Всё рядом")
            st.caption(
                "После составления маршрута появятся только доступные координаты каталога. "
                "Линия пути не моделируется."
            )
        with budget_panel:
            st.subheader("Бюджет поездки")
            st.caption(
                "Здесь будут билеты, питание и местный транспорт. "
                "Неизвестные суммы не считаются бесплатными."
            )

if trip_result is not None:
    render_trip_result(
        trip_result,
        route_container=route_panel,
        map_container=map_panel,
        budget_container=budget_panel,
        test_fixture=st.session_state.get("test_fixture", False),
    )
