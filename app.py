from datetime import date

import streamlit as st
from pydantic import ValidationError

from src.contracts.models import SCHEMA_VERSION, TripRequest, TripResult
from src.planner.service import plan_trip
from src.ui.results import render_trip_result
from src.ui.theme import apply_theme

st.set_page_config(page_title="Маршрут по Алматы · AI Travel Planner", page_icon="🌿", layout="wide")
apply_theme()

st.title("Маршрут по Алматы")
st.markdown("Подберите поездку по интересам и посмотрите, на чём основаны маршрут и расходы.")
st.caption("Алматы · 1 путешественник · русский язык · 1–3 дня · KZT")
st.info(
    "Бронирование, оплата, проживание и дорога до Алматы не входят. "
    "Неизвестные часы и расходы не считаются подтверждёнными или бесплатными."
)
with st.expander("Справка и ограничения планирования"):
    st.write(
        "Генерация вызывается только кнопкой отправки формы и может использовать квоту сервиса. "
        "Поддерживается только Алматы. Бюджет относится ко всей поездке одного человека; "
        "в него входят билеты, питание и местный транспорт. Неизвестные цены и часы остаются "
        "неизвестными. Карта показывает только координаты из каталога и не строит маршрут."
    )
    st.write(
        "Часть цен и часов относится к сохранённому снимку каталога и может измениться. "
        "Редакционные оценки и их основания отмечаются отдельно от опубликованных цен. "
        "Дополнительные описания, аккаунты и публикации не заменяют проверки расписания."
    )

form_column, route_column, side_column = st.columns([1, 2.1, 1.15], gap="medium")
form_error = None
submitted = False

with form_column:
    st.subheader("Параметры поездки")
    interest_labels = {
        "culture": "Культура",
        "history": "История",
        "nature": "Природа",
        "food": "Еда",
        "walking": "Прогулки",
    }
    with st.form("trip_form", border=False):
        start_date = st.date_input("Дата начала", value=date.today(), key="start_date")
        end_date = st.date_input("Дата окончания", value=date.today(), key="end_date")
        budget_kzt = st.number_input(
            "Бюджет на всю поездку, KZT",
            min_value=1,
            value=10000,
            step=1000,
            key="budget_kzt",
        )
        interests = st.multiselect(
            "Интересы",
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
    st.caption("Только отправка формы запускает планирование.")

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

if form_error:
    with form_column:
        st.error(form_error)

if "trip_result" in st.session_state:
    try:
        trip_result = TripResult.model_validate(st.session_state["trip_result"])
    except ValidationError:
        with route_column:
            st.error("Результат не соответствует контракту TripResult и не может быть показан.")
    else:
        render_trip_result(
            trip_result,
            route_container=route_column,
            map_container=side_column,
            budget_container=side_column,
            test_fixture=st.session_state.get("test_fixture", False),
        )
else:
    with route_column:
        st.subheader("Ваш маршрут")
        st.write("Укажите даты, бюджет и интересы, затем отправьте форму.")
        st.caption("Результат появится здесь и останется доступен при переключении дней.")
    with side_column:
        st.subheader("Карта и бюджет")
        st.caption("Появятся после отправки формы; карта покажет только известные координаты.")
