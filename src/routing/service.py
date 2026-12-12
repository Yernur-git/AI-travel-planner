"""Resolve adjacent legs and lower bounds across unlocated stops."""
from datetime import datetime, timedelta
import math
from zoneinfo import ZoneInfo

from src.schedule import TransferEstimate
from .models import PROFILES, RoutingLeg, RoutingRequest, RoutingResult
from .provider import RoutingError, RoutingSession, load_routing_settings

BUFFER_RULE = "Резерв: max(5 мин, ceil(20% округлённого времени ORS)); редакционное допущение."


def minutes(value):
    h, m = map(int, value.split(":"))
    return h * 60 + m


class RoutingContext:
    def __init__(self, mode, session):
        self.mode = mode
        self.session = session
        self.legs = []

    def resolve(self, draft, selection):
        self.legs = []
        estimates = {}
        places = {p.place_id: p for p in selection.places}
        for day in draft.days:
            activities = day.activities
            pairs = {(i, i + 1) for i in range(len(activities) - 1)}
            located = [i for i, a in enumerate(activities)
                       if a.place_id in places and places[a.place_id].coordinates is not None]
            pairs.update(zip(located, located[1:]))
            for i, j in sorted(pairs):
                left, right = activities[i], activities[j]
                via = activities[i + 1:j]
                departure = datetime.combine(day.date, datetime.strptime(left.end_time, "%H:%M").time(),
                                             tzinfo=ZoneInfo("Asia/Almaty"))
                available = minutes(right.start_time) - minutes(left.end_time)
                # Break/meal time cannot simultaneously be used for road travel.
                available -= sum(minutes(a.end_time) - minutes(a.start_time) for a in via)
                leg = RoutingLeg(
                    date=day.date, from_activity_id=left.activity_id, to_activity_id=right.activity_id,
                    from_place_id=left.place_id, to_place_id=right.place_id,
                    travel_mode=self.mode, profile=PROFILES[self.mode], departure_at=departure,
                    unknown_reason="UNRESOLVED",
                    available_minutes=available, via_activity_ids=[a.activity_id for a in via],
                )
                lp, rp = places.get(left.place_id), places.get(right.place_id)
                try:
                    route = self.session.route(lp.coordinates if lp else None,
                                               rp.coordinates if rp else None, self.mode)
                except RoutingError as exc:
                    leg.unknown_reason = exc.code
                    leg.http_status = exc.http_status
                    leg.provider_error_code = exc.provider_error_code
                else:
                    duration = math.ceil(route.duration_seconds / 60)
                    buffer = max(5, math.ceil(duration * .2))
                    required = duration + buffer
                    leg.unknown_reason = None
                    leg.distance_m = route.distance_m
                    leg.duration_seconds = route.duration_seconds
                    leg.duration_minutes = duration
                    leg.buffer_minutes = buffer
                    leg.required_minutes = required
                    leg.arrival_at = departure + timedelta(minutes=duration)
                    leg.ready_at = departure + timedelta(minutes=required)
                    leg.checked_at = route.checked_at
                    estimates[(left.place_id, right.place_id)] = TransferEstimate(required, BUFFER_RULE)
                if via:
                    leg.limitations += " Прямой участок — нижняя граница; путь через промежуточные " \
                                       "остановки неизвестен. arrival_at/ready_at — самые ранние оценки без остановок."
                self.legs.append(RoutingLeg.model_validate(leg.model_dump()))
        return estimates

    def budget_draft(self, draft):
        # Preserve old contracts and Rahat's calculator. No bus reserve for these modes.
        result = draft.model_copy(deep=True)
        for day in result.days:
            for transfer in day.transfers:
                transfer.cost_basis_ids = []
                transfer.duration_minutes = None
                transfer.method = "unknown"
        return result


def plan_trip_with_routing(request: RoutingRequest, *, routing_session=None, **planner_dependencies):
    """Explicit submit only. Defaults may call Gemini; tests inject transport.

    Reading a saved RoutingResult never calls this function or the provider.
    A fresh RoutingSession bounds all attempts of this one plan.
    """
    from src.planner.service import plan_trip
    request = RoutingRequest.model_validate(request.model_dump())
    context = RoutingContext(request.travel_mode, routing_session if routing_session is not None
                             else RoutingSession(load_routing_settings()))
    result = plan_trip(request.trip, _routing=context, **planner_dependencies)
    # Never publish legs of a rejected previous candidate.
    return RoutingResult(travel_mode=request.travel_mode, result=result,
                         legs=context.legs if result.itinerary is not None else [],
                         routing_requests=context.session.calls)
