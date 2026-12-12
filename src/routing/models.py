"""Routing-only wire envelope. Historical contracts remain unchanged."""
from typing import Literal
from datetime import timedelta
import math
from pydantic import Field, model_validator
from src.contracts.models import (
    AwareDatetime, CalendarDate, ContractModel, Money, Text, TripRequest, TripResult,
)

TravelMode = Literal["walking", "cycling", "car", "taxi"]
PROFILES = {"walking": "foot-walking", "cycling": "cycling-regular",
            "car": "driving-car", "taxi": "driving-car"}
SOURCE = "https://openrouteservice.org/"
ATTRIBUTION = "© openrouteservice by HeiGIT | Data from OpenStreetMap; CC-BY-SA 4.0"
LIMITATIONS = (
    "Оценка дорожной сети, без live traffic, пробок и различий будней/выходных. "
    "Резерв — редакционное допущение, время не гарантировано. "
    "Такси: только автомобильное движение, без подачи, цены и специальных полос. "
    "Общественный транспорт, ожидания и пересадки не рассчитаны."
)

class RoutingRequest(ContractModel):
    schema_version: Literal["routing-v1"]
    trip: TripRequest
    travel_mode: TravelMode

class RoutingLeg(ContractModel):
    date: CalendarDate
    from_activity_id: Text
    to_activity_id: Text
    from_place_id: Text | None
    to_place_id: Text | None
    travel_mode: TravelMode
    profile: Text
    provider: Literal["openrouteservice"] = "openrouteservice"
    distance_m: float | None = Field(default=None, ge=0, strict=True)
    duration_seconds: float | None = Field(default=None, ge=0, strict=True)
    duration_minutes: Money | None = None
    buffer_minutes: Money | None = None
    required_minutes: Money | None = None
    departure_at: AwareDatetime
    arrival_at: AwareDatetime | None = None
    ready_at: AwareDatetime | None = None
    unknown_reason: Text | None = None
    http_status: int | None = Field(default=None, strict=True, ge=100, le=599)
    provider_error_code: int | None = Field(default=None, strict=True, ge=0, le=2_147_483_647)
    via_activity_ids: list[Text] = Field(default_factory=list)
    available_minutes: int
    source_url: Text = SOURCE
    attribution: Text = ATTRIBUTION
    limitations: Text = LIMITATIONS
    checked_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_estimate(self):
        if self.profile != PROFILES[self.travel_mode]:
            raise ValueError("Profile must match travel mode")
        if self.from_activity_id == self.to_activity_id:
            raise ValueError("Leg must connect distinct activities")
        values = [self.distance_m, self.duration_seconds, self.duration_minutes,
                  self.buffer_minutes, self.required_minutes, self.arrival_at,
                  self.ready_at, self.checked_at]
        if self.unknown_reason is not None:
            if any(v is not None for v in values):
                raise ValueError("Unknown leg cannot contain a route estimate")
        else:
            if any(v is None for v in values):
                raise ValueError("Known leg needs complete routing evidence")
            if self.duration_minutes != math.ceil(self.duration_seconds / 60):
                raise ValueError("Duration must round seconds up to minutes")
            if self.buffer_minutes != max(5, math.ceil(self.duration_minutes * .2)):
                raise ValueError("Buffer must follow the editorial rule")
            if self.required_minutes != self.duration_minutes + self.buffer_minutes:
                raise ValueError("Required time must include buffer")
            if self.arrival_at != self.departure_at + timedelta(minutes=self.duration_minutes):
                raise ValueError("Arrival contradicts travel duration")
            if self.ready_at != self.arrival_at + timedelta(minutes=self.buffer_minutes):
                raise ValueError("Ready time contradicts buffer")
        return self

class RoutingResult(ContractModel):
    schema_version: Literal["routing-v1"] = "routing-v1"
    travel_mode: TravelMode
    result: TripResult
    legs: list[RoutingLeg]
    routing_requests: Money

    @model_validator(mode="after")
    def validate_links(self):
        if self.result.itinerary is None:
            if self.legs:
                raise ValueError("Rejected plan cannot publish legs")
            return self
        activities = {(day.date, a.activity_id): a for day in self.result.itinerary for a in day.activities}
        seen = set()
        for leg in self.legs:
            key = (leg.date, leg.from_activity_id, leg.to_activity_id)
            if key in seen or leg.travel_mode != self.travel_mode:
                raise ValueError("Duplicate leg or inconsistent travel mode")
            seen.add(key)
            for aid, pid in [(leg.from_activity_id, leg.from_place_id),
                             (leg.to_activity_id, leg.to_place_id)]:
                activity = activities.get((leg.date, aid))
                if activity is None or activity.place_id != pid:
                    raise ValueError("Leg must reference itinerary activities and places")
            if any((leg.date, aid) not in activities for aid in leg.via_activity_ids):
                raise ValueError("Intermediate activity absent from itinerary")
        return self
