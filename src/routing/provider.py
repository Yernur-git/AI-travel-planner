"""Bounded ORS Directions client; secrets never enter URLs, repr or errors."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import io
import re
import math
import os
from pathlib import Path
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler

from dotenv import dotenv_values
from src.contracts.models import Coordinates
from .models import PROFILES

ENDPOINT = "https://api.heigit.org/openrouteservice/v2/directions"
MAX_REQUESTS = 12
TIMEOUT_SECONDS = 8
MAX_RESPONSE_BYTES = 1_000_000

class RoutingError(Exception):
    def __init__(self, code, *, http_status=None, provider_error_code=None):
        self.code = code
        self.http_status = http_status if type(http_status) is int and 100 <= http_status <= 599 else None
        self.provider_error_code = safe_provider_code(provider_error_code)
        super().__init__(code)

    def diagnostic(self):
        return {"http_status": self.http_status, "provider_error_code": self.provider_error_code}


def safe_provider_code(value):
    return value if type(value) is int and 0 <= value <= 2_147_483_647 else None


def provider_code(raw):
    if isinstance(raw, dict) and isinstance(raw.get("error"), dict):
        return safe_provider_code(raw["error"].get("code"))
    return None


def classify_error(http_status, ors_code):
    if http_status in (401, 403):
        return "ACCESS_DENIED"
    if http_status == 429:
        return "QUOTA_EXCEEDED"
    if http_status is not None and http_status >= 500:
        return "API_ERROR"
    if ors_code == 2010:
        return "POINT_NOT_FOUND"
    if ors_code == 2009:
        return "NO_ROUTE"
    if ors_code is not None or http_status == 400:
        return "ROUTE_REJECTED"
    return "HTTP_NOT_FOUND" if http_status == 404 else "API_ERROR"

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

@dataclass(frozen=True)
class RoutingSettings:
    api_key: str = field(repr=False)


def load_routing_settings(env_file=None):
    # Parse only the dedicated routing field. Never load/print Gemini settings.
    path = Path(env_file) if env_file is not None else Path(__file__).resolve().parents[2] / ".env"
    if "ORS_API_KEY" in os.environ:
        return RoutingSettings(os.environ["ORS_API_KEY"].strip())
    try:
        # Pass only the ORS assignment to dotenv; other secrets are never parsed.
        lines = []
        if path.is_file():
            with path.open(encoding="utf-8-sig") as stream:
                for line in stream:
                    if re.match(r"^\s*(?:export\s+)?ORS_API_KEY\s*=", line):
                        lines.append(line)
        values = dotenv_values(stream=io.StringIO("".join(lines)), interpolate=False)
    except (OSError, UnicodeError):
        return RoutingSettings("")
    return RoutingSettings((values.get("ORS_API_KEY") or "").strip())


def http_transport(settings, profile, coordinates):
    request = Request(
        f"{ENDPOINT}/{profile}/json",
        data=json.dumps({"coordinates": coordinates, "units": "m", "instructions": False,
                         "geometry": False, "radiuses": [100, 100]}).encode(),
        headers={"Authorization": settings.api_key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise RoutingError("INVALID_RESPONSE")
            return json.loads(body)
    except HTTPError as exc:
        status = exc.code
        ors_code = None
        try:
            # Body lives only in this bounded local buffer. Extract one numeric
            # code; never retain message, request, headers or raw error body.
            body = exc.read(MAX_RESPONSE_BYTES + 1)
            if len(body) <= MAX_RESPONSE_BYTES:
                ors_code = provider_code(json.loads(body))
        except (OSError, ValueError, UnicodeError, TypeError):
            pass
        finally:
            exc.close()
        raise RoutingError(classify_error(status, ors_code), http_status=status,
                           provider_error_code=ors_code) from None
    except (TimeoutError, socket.timeout):
        raise RoutingError("TIMEOUT") from None
    except URLError as exc:
        code = "TIMEOUT" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "NETWORK_ERROR"
        raise RoutingError(code) from None
    except (ValueError, UnicodeError):
        raise RoutingError("INVALID_RESPONSE") from None

@dataclass(frozen=True)
class Route:
    distance_m: float
    duration_seconds: float
    checked_at: datetime


def parse_route(raw):
    try:
        if "error" in raw:
            code = provider_code(raw)
            raise RoutingError(classify_error(None, code), provider_error_code=code)
        summary = raw["routes"][0]["summary"]
        distance, duration = summary["distance"], summary["duration"]
        if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0
               for v in (distance, duration)):
            raise ValueError
        return Route(float(distance), float(duration), datetime.now(timezone.utc))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise RoutingError("INVALID_RESPONSE") from None


class RoutingSession:
    """One plan, all three corrections. No retries; memory cache only for this plan.

    ORS is static: no departure parameter is sent. Never use this key design for
    a future time-dependent provider. Instantiate a fresh session on each submit.
    """
    def __init__(self, settings, *, transport=http_transport, max_requests=MAX_REQUESTS,
                 clock=time.monotonic):
        if type(max_requests) is not int or not 1 <= max_requests <= MAX_REQUESTS:
            raise ValueError("max_requests must be 1..12")
        self.settings = settings
        self.transport = transport
        self.max_requests = max_requests
        self.calls = 0
        self._cache = {}
        self._stop = None
        self._clock = clock
        self._elapsed = 0.0

    def route(self, left, right, mode):
        if mode not in PROFILES:
            raise ValueError("Unknown travel mode")
        if left is None or right is None:
            raise RoutingError("MISSING_COORDINATES")
        left = Coordinates.model_validate(left.model_dump())
        right = Coordinates.model_validate(right.model_dump())
        profile = PROFILES[mode]
        coords = ((left.longitude, left.latitude), (right.longitude, right.latitude))
        key = (ENDPOINT, profile, coords, "m", False, False, (100, 100), "static-v1")
        if key in self._cache:
            cached = self._cache[key]
            if isinstance(cached, tuple):
                raise RoutingError(cached[0], http_status=cached[1], provider_error_code=cached[2])
            return cached
        if not self.settings.api_key:
            raise RoutingError("MISSING_KEY")
        if self._stop:
            raise RoutingError(self._stop[0], http_status=self._stop[1], provider_error_code=self._stop[2])
        if self.calls >= self.max_requests or self._elapsed > 32:
            raise RoutingError("REQUEST_LIMIT")
        self.calls += 1
        started = self._clock()
        try:
            raw = self.transport(self.settings, profile, coords)
            route = parse_route(raw)
            self._cache[key] = route
            self._elapsed += self._clock() - started
            return route
        except RoutingError as exc:
            failure = (exc.code, exc.http_status, exc.provider_error_code)
        except Exception:
            failure = ("API_ERROR", None, None)
        self._elapsed += self._clock() - started
        self._cache[key] = failure
        if failure[0] not in {"NO_ROUTE", "POINT_NOT_FOUND", "ROUTE_REJECTED"}:
            self._stop = failure
        raise RoutingError(failure[0], http_status=failure[1], provider_error_code=failure[2]) from None
