"""Small ORS-only smoke. Never imports or invokes Gemini generation.

python -m src.routing smoke --live --output output/routing-smoke.json
Budget: max 3 HTTP calls, one directed pair, 3 distinct ORS profiles, no retries.
Taxi reuses driving-car; it is not a separately verified taxi service.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from src.catalog import load_catalog
from .models import ATTRIBUTION, LIMITATIONS, PROFILES
from .provider import ENDPOINT, RoutingError, RoutingSession, load_routing_settings


def smoke(output):
    catalog = load_catalog()
    places = {p.place_id: p for p in catalog._places}
    left, right = places['almaty-panfilov-park'], places['almaty-green-bazaar']
    settings = load_routing_settings()
    session = RoutingSession(settings, max_requests=3)
    rows = []
    for mode, profile in PROFILES.items():
        row = {"travel_mode": mode, "profile": profile}
        try:
            route = session.route(left.coordinates, right.coordinates, mode)
        except RoutingError as exc:
            row.update(status="unknown", unknown_reason=exc.code, **exc.diagnostic())
        else:
            row.update(status="routed", distance_m=route.distance_m,
                       duration_seconds=route.duration_seconds, checked_at=route.checked_at.isoformat())
        rows.append(row)
    result = {
        "evidence_version": "routing-smoke-v1", "executed_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": ENDPOINT, "catalog_version": catalog.version,
        "from_place_id": left.place_id, "to_place_id": right.place_id,
        "coordinates_lon_lat": [[p.coordinates.longitude,p.coordinates.latitude] for p in (left,right)],
        "coordinate_sources": [{"source_id": s.source_id,"url": str(s.url),
            "checked_at": s.checked_at.isoformat()} for s in catalog._sources
            if s.source_id in set(left.fact_source_ids['coordinates']+right.fact_source_ids['coordinates'])],
        "coordinate_scope": "Каталожные точки мест; точный вход не подтверждён. Snap radius <=100m.",
        "max_requests": 3, "http_calls": session.calls, "rows": rows,
        "attribution": ATTRIBUTION, "limitations": LIMITATIONS,
        "taxi_scope": "Повторное использование driving-car, без проверки подачи, цены и taxi-only полос.",
        "gemini_calls": 0,
    }
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
    print(json.dumps({"http_calls":session.calls,"results":rows,"saved":str(target)},ensure_ascii=False))
    return 0 if all(r['status']=='routed' for r in rows) else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['smoke'])
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--output',default='output/routing-smoke.json')
    args=parser.parse_args()
    if not args.live:
        parser.error('Smoke requires explicit --live; maximum 3 routing calls, zero Gemini calls.')
    return smoke(args.output)

if __name__=='__main__':
    raise SystemExit(main())
