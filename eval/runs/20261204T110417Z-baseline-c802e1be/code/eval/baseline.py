"""Fixed catalogue order, no LLM or fabricated travel facts."""

from datetime import timedelta

from src.catalog.catalog import WEEKDAYS
from src.contracts.models import Activity, DraftDay, PlanDraft, Transfer

VERSION = "catalog-id-order-v1"


def build_baseline(request, selection):
    """Up to two visits/day, ascending place_id, no repeats or optimisation.

    Start at 10:00; reserve 60 minutes after each visit. Move to the first
    known opening interval that fits; unknown hours stay unknown. A 45 minute
    meal after visits has no claimed venue. Reserves are policy, not evidence
    of travel time. Budget filtering is intentionally absent, as in search().
    """
    used = set()
    days = []
    for offset in range((request.end_date - request.start_date).days + 1):
        day = request.start_date + timedelta(days=offset)
        cursor = 600
        activities = []
        for place in sorted(selection.places, key=lambda p: p.place_id):
            if place.place_id in used:
                continue
            hours = place.opening_hours
            intervals = None if hours is None else hours.exceptions.get(
                day, hours.weekly.get(WEEKDAYS[day.weekday()]))
            duration = place.visit_duration_minutes
            start = cursor
            if intervals is not None:
                fits = [max(cursor, int(i.start_time[:2]) * 60 + int(i.start_time[3:]))
                        for i in intervals
                        if max(cursor, int(i.start_time[:2]) * 60 + int(i.start_time[3:]))
                        + duration <= int(i.end_time[:2]) * 60 + int(i.end_time[3:])]
                if not fits:
                    continue
                start = min(fits)
            if start + duration > 17 * 60:
                continue
            def clock(minutes):
                return f"{minutes // 60:02}:{minutes % 60:02}"
            activities.append(Activity(
                activity_id=f"d{offset}-v{len(activities)}", kind="visit",
                place_id=place.place_id, start_time=clock(start), end_time=clock(start + duration),
                reason="Совпадение тегов интересов; фиксированный порядок ID.",
                source_ids=place.fact_source_ids["name"], cost_basis_ids=[place.entry_price.basis_id]))
            used.add(place.place_id)
            cursor = start + duration + 60
            if len(activities) == 2:
                break
        if not activities:
            return None
        food = next((b for b in selection.cost_bases if b.category == "food"), None)
        activities.append(Activity(
            activity_id=f"d{offset}-meal", kind="meal", place_id=None,
            start_time=clock(cursor), end_time=clock(cursor + 45),
            reason="Один приём пищи без подтверждённого заведения и полноты питания за день.",
            source_ids=list(food.source_ids) if food else [],
            cost_basis_ids=[food.basis_id] if food else []))
        transport = next((b for b in selection.cost_bases if b.category == "transport"), None)
        transfers = [Transfer(from_activity_id=a.activity_id, to_activity_id=b.activity_id,
                              duration_minutes=None, method="unknown",
                              cost_basis_ids=[transport.basis_id] if transport else [])
                     for a, b in zip(activities, activities[1:])]
        days.append(DraftDay(date=day, activities=activities, transfers=transfers))
    return PlanDraft(days=days, assumptions=[
        "Длительности визитов — редакционные оценки каталога; запас 60 минут не проверяет переходы.",
        "До двух визитов и один meal в день; питание за весь день не подтверждено.",
        "Даты относятся к историческому снимку; будущая/прошлая применимость фактов не гарантирована."])
