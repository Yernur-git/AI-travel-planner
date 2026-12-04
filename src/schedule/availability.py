"""Date-specific hours shared by prompts, checks and repair feedback."""

from datetime import timedelta

from src.catalog.catalog import WEEKDAYS


def availability(place, date):
    hours = place.opening_hours
    intervals = None if hours is None else hours.exceptions.get(
        date, hours.weekly.get(WEEKDAYS[date.weekday()]))
    merged = []
    for interval in sorted(intervals or [], key=lambda item: item.start_time):
        if merged and interval.start_time <= merged[-1]["end_time"]:
            merged[-1]["end_time"] = max(merged[-1]["end_time"], interval.end_time)
        else:
            merged.append(interval.model_dump(mode="json"))
    return {"place_id": place.place_id, "date": date.isoformat(),
            "status": "unknown" if intervals is None else "open" if intervals else "closed",
            "allowed_intervals": None if intervals is None else merged}


def trip_availability(request, selection):
    return [availability(place, request.start_date + timedelta(days=i))
            for place in selection.places
            for i in range((request.end_date - request.start_date).days + 1)]


def schedule_feedback(issue, draft, selection):
    result = issue.model_dump(mode="json")
    if issue.code != "OUTSIDE_OPENING_HOURS":
        return result
    activity = next(a for d in draft.days if d.date == issue.date
                    for a in d.activities if a.activity_id == issue.activity_id)
    place = next(p for p in selection.places if p.place_id == activity.place_id)
    result.update(availability(place, issue.date))
    result["proposed_visit"] = {"start_time": activity.start_time, "end_time": activity.end_time}
    return result
