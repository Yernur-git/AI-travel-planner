"""Synthetic offline routing fixtures. Never call network or Gemini."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import io
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
from pydantic import ValidationError

from src.ai.gemini import Settings
from src.catalog import Catalog, load_catalog
from src.contracts.models import Coordinates, OpeningHours, PlanDraft, TripRequest, TripResult, SupportedFact
from src.routing import (RoutingError, RoutingRequest, RoutingResult, RoutingSession,
                         RoutingSettings, plan_trip_with_routing)
from src.routing.models import PROFILES
from src.routing.provider import ENDPOINT, http_transport, load_routing_settings, parse_route
from src.routing.service import RoutingContext
from src.schedule import check_schedule

ROOT = Path(__file__).resolve().parents[1]
A = Coordinates(latitude=43.25, longitude=76.94)
B = Coordinates(latitude=43.26, longitude=76.95)


def response(distance=1234.5, duration=601):
    return {"routes": [{"summary": {"distance": distance, "duration": duration}}]}


@pytest.mark.parametrize("mode,profile", list(PROFILES.items()))
def test_profiles_direction_units_cache(mode, profile):
    calls = []
    def provider(settings, selected, coords):
        calls.append((selected, coords))
        return response()
    session = RoutingSession(RoutingSettings("synthetic-secret"), transport=provider)
    first = session.route(A, B, mode)
    assert first.distance_m == 1234.5 and first.duration_seconds == 601
    assert session.route(A, B, mode) is first
    session.route(B, A, mode)
    assert calls == [(profile, ((76.94, 43.25), (76.95, 43.26))),
                     (profile, ((76.95, 43.26), (76.94, 43.25)))]
    assert "synthetic-secret" not in repr(session.settings)


def test_cache_coordinates_profile_and_sessions():
    calls = []
    def provider(*args):
        calls.append(args[1:])
        return response()
    s = RoutingSession(RoutingSettings("test"), transport=provider)
    s.route(A, B, "car")
    s.route(A, B, "taxi")  # same static ORS profile
    s.route(A, B, "cycling")
    s.route(A, Coordinates(latitude=43.261, longitude=76.95), "cycling")
    RoutingSession(RoutingSettings("test"), transport=provider).route(A, B, "car")
    assert len(calls) == 4


@pytest.mark.parametrize("left,key,code", [(None, "x", "MISSING_COORDINATES"),
                                            (A, "", "MISSING_KEY")])
def test_missing_inputs_no_io(left, key, code):
    s = RoutingSession(RoutingSettings(key), transport=lambda *a: pytest.fail("I/O"))
    with pytest.raises(RoutingError, match=code):
        s.route(left, B, "walking")
    assert s.calls == 0


@pytest.mark.parametrize("raw,code", [({}, "INVALID_RESPONSE"), ({"routes": []}, "INVALID_RESPONSE"),
    (response(duration=True), "INVALID_RESPONSE"), (response(duration="60"), "INVALID_RESPONSE"),
    (response(distance=-1), "INVALID_RESPONSE"), (response(duration=float('inf')), "INVALID_RESPONSE"),
    (response(duration=float('nan')), "INVALID_RESPONSE"),
    ({"error": {"code": 2009}}, "NO_ROUTE"), ({"error": {"code": 2010}}, "POINT_NOT_FOUND"),
    ({"error": {"code": 2004}}, "ROUTE_REJECTED")])
def test_invalid_routes(raw, code):
    with pytest.raises(RoutingError, match=code):
        parse_route(raw)


@pytest.mark.parametrize("code", ["QUOTA_EXCEEDED", "TIMEOUT", "ACCESS_DENIED", "NETWORK_ERROR"])
def test_failure_stops_more_io_and_never_leaks(code):
    def failing(*args):
        raise RoutingError(code)
    s = RoutingSession(RoutingSettings("synthetic-secret"), transport=failing)
    for left, right in [(A, B), (A, B), (B, A)]:
        with pytest.raises(RoutingError, match=code) as caught:
            s.route(left, right, "car")
        assert "synthetic-secret" not in str(caught.value)
    assert s.calls == 1


def test_unexpected_error_is_sanitized():
    def failing(*args):
        raise RuntimeError("synthetic-secret")
    s = RoutingSession(RoutingSettings("synthetic-secret"), transport=failing)
    with pytest.raises(RoutingError, match="API_ERROR") as caught:
        s.route(A, B, "car")
    assert "synthetic-secret" not in str(caught.value)


def test_no_route_cached_but_other_pairs_allowed():
    s = RoutingSession(RoutingSettings("test"), transport=lambda *a: {"error": {"code": 2009}})
    for left, right in [(A, B), (A, B), (B, A)]:
        with pytest.raises(RoutingError, match="NO_ROUTE"):
            s.route(left, right, "walking")
    assert s.calls == 2


def test_request_and_elapsed_limits():
    s = RoutingSession(RoutingSettings("test"), transport=lambda *a: response(), max_requests=1)
    s.route(A, B, "walking")
    with pytest.raises(RoutingError, match="REQUEST_LIMIT"):
        s.route(B, A, "walking")
    ticks = iter([0, 33])
    s = RoutingSession(RoutingSettings("test"), transport=lambda *a: response(), clock=lambda: next(ticks))
    s.route(A, B, "walking")
    with pytest.raises(RoutingError, match="REQUEST_LIMIT"):
        s.route(B, A, "walking")


@pytest.mark.parametrize("error,code", [(HTTPError(ENDPOINT, 429, "secret", {}, io.BytesIO()), "QUOTA_EXCEEDED"),
    (HTTPError(ENDPOINT, 403, "secret", {}, io.BytesIO()), "ACCESS_DENIED"),
    (HTTPError(ENDPOINT, 500, "secret", {}, io.BytesIO()), "API_ERROR"),
    (TimeoutError("secret"), "TIMEOUT"), (URLError(TimeoutError()), "TIMEOUT"),
    (URLError("secret"), "NETWORK_ERROR")])
def test_http_errors(monkeypatch, error, code):
    class Opener:
        def open(self, request, timeout):
            assert timeout == 8
            assert request.full_url == ENDPOINT + '/foot-walking/json'
            assert "secret" not in request.full_url
            assert request.headers['Authorization'] == 'secret'
            assert json.loads(request.data)['units'] == 'm'
            raise error
    monkeypatch.setattr('src.routing.provider.build_opener', lambda *a: Opener())
    with pytest.raises(RoutingError, match=code) as caught:
        http_transport(RoutingSettings("secret"), "foot-walking", ((76.94,43.25),(76.95,43.26)))
    assert "secret" not in str(caught.value)


@pytest.fixture
def trip():
    request = TripRequest.model_validate_json((ROOT/'data/gemini-request.example.json').read_text())
    catalog = load_catalog()
    # Fixtures only: explicit verified coordinates and hours are synthetic here.
    ids = ['almaty-central-museum', 'almaty-panfilov-park']
    hours = OpeningHours(weekly={k: [{"start_time":"09:00", "end_time":"18:00"}]
        for k in ['mon','tue','wed','thu','fri','sat','sun']}, exceptions={}, source_ids=[])
    places = [p.model_copy(update={"coordinates": A if p.place_id == ids[0] else B,
                                  "fact_source_ids": dict(p.fact_source_ids, coordinates=["synthetic-routing"]),
                                  "opening_hours": hours.model_copy(update={"source_ids": ["synthetic-routing"]})}) if p.place_id in ids else p
              for p in catalog._places]
    source = catalog._sources[0].model_copy(update={"source_id": "synthetic-routing", "supports": [
        SupportedFact(entity_id=pid,field=field,value="synthetic test fixture")
        for pid in ids for field in ["coordinates","opening_hours"]]})
    catalog = Catalog(places, list(catalog._sources)+[source], 'synthetic-routing', cost_bases=catalog._cost_bases)
    selection = catalog.search()
    activities = []
    for aid, pid, start, end in [('a',ids[0],'10:00','11:30'),('b',ids[1],'11:30','12:30')]:
        p = next(p for p in selection.places if p.place_id == pid)
        activities.append(dict(activity_id=aid,kind='visit',place_id=pid,start_time=start,end_time=end,
                               reason='synthetic',source_ids=p.fact_source_ids['name'],
                               cost_basis_ids=[p.entry_price.basis_id]))
    activities.append(dict(activity_id='meal',kind='meal',place_id=None,start_time='13:00',end_time='13:30',
                           reason='synthetic',source_ids=[],cost_basis_ids=[]))
    raw = dict(days=[dict(date=str(request.start_date), activities=activities, transfers=[
        dict(from_activity_id=l['activity_id'],to_activity_id=r['activity_id'],duration_minutes=None,
             method='unknown',cost_basis_ids=[]) for l,r in zip(activities,activities[1:])])], assumptions=[])
    return request, catalog, raw


@pytest.mark.parametrize('seconds,duration,buffer', [(0,0,5),(60,1,5),(61,2,5),(1501,26,6),(6000,100,20)])
def test_rounding_buffer_timestamps(trip, seconds, duration, buffer):
    req, catalog, raw = trip
    ctx = RoutingContext('walking',RoutingSession(RoutingSettings('test'),transport=lambda *a: response(duration=seconds)))
    estimates = ctx.resolve(PlanDraft.model_validate(raw),catalog.search())
    leg = ctx.legs[0]
    assert (leg.duration_minutes, leg.buffer_minutes,leg.required_minutes) == (duration,buffer,duration+buffer)
    assert leg.arrival_at-leg.departure_at == timedelta(minutes=duration)
    assert leg.ready_at-leg.arrival_at == timedelta(minutes=buffer)
    assert estimates[(leg.from_place_id,leg.to_place_id)].duration_minutes == duration+buffer
    assert leg.departure_at.utcoffset() == timedelta(hours=5)
    assert ctx.legs[-1].unknown_reason == 'MISSING_COORDINATES'


def test_back_to_back_repair_closing_and_cache(trip):
    req,catalog,bad=trip
    after_closing=deepcopy(bad)
    after_closing['days'][0]['activities'][1].update(start_time='17:30',end_time='18:30')
    after_closing['days'][0]['activities'][2].update(start_time='18:40',end_time='19:10')
    fixed=deepcopy(bad)
    fixed['days'][0]['activities'][1].update(start_time='11:50',end_time='12:50')
    prompts=[]
    responses=iter([bad,after_closing,fixed])
    def model(settings,prompt,schema):
        prompts.append(prompt)
        return json.dumps(next(responses))
    s=RoutingSession(RoutingSettings('test'),transport=lambda *a:response())
    result=plan_trip_with_routing(RoutingRequest(schema_version='routing-v1',trip=req,travel_mode='taxi'),
        routing_session=s,catalog=catalog,settings=Settings('synthetic'),transport=model)
    assert result.result.status == 'partial' and result.result.metadata.attempts == 3
    assert 'INSUFFICIENT_TRANSFER_TIME' in prompts[1]
    assert 'OUTSIDE_OPENING_HOURS' in prompts[2]
    assert result.routing_requests == 1
    assert result.legs[0].departure_at.strftime('%H:%M') == '11:30'
    assert all(item.amount_kzt is None for item in result.result.budget.items if item.category=='transport')
    encoded=result.model_dump_json()
    assert RoutingResult.model_validate_json(encoded) == result
    assert TripResult.model_validate_json(result.result.model_dump_json()) == result.result
    assert s.calls==1  # serializing/rendering saved state makes no I/O


@pytest.mark.parametrize('kind', ['meal','break'])
def test_unlocated_stop_cannot_hide_travel(trip,kind):
    req,catalog,raw=trip
    acts=raw['days'][0]['activities']
    acts[2].update(kind=kind,start_time='11:30',end_time='12:00')
    acts[1].update(start_time='12:00',end_time='13:00')
    acts[:]=[acts[0],acts[2],acts[1]]
    raw['days'][0]['transfers']=[dict(from_activity_id=l['activity_id'],to_activity_id=r['activity_id'],
        duration_minutes=None,method='unknown',cost_basis_ids=[]) for l,r in zip(acts,acts[1:])]
    draft=PlanDraft.model_validate(raw)
    ctx=RoutingContext('cycling',RoutingSession(RoutingSettings('test'),transport=lambda *a:response()))
    estimates=ctx.resolve(draft,catalog.search())
    check=check_schedule(req,draft,catalog.search(),transfer_estimates=estimates)
    assert check.status=='invalid'
    assert 'INSUFFICIENT_TRANSFER_TIME' in [i.code for i in check.issues]
    bridge=next(l for l in ctx.legs if l.via_activity_ids)
    assert bridge.available_minutes==0 and bridge.via_activity_ids==['meal']
    assert sum(l.unknown_reason=='MISSING_COORDINATES' for l in ctx.legs)==2
    acts[2].update(start_time='12:20',end_time='13:20')
    draft=PlanDraft.model_validate(raw)
    estimates=ctx.resolve(draft,catalog.search())
    assert check_schedule(req,draft,catalog.search(),transfer_estimates=estimates).status=='unknown'


def test_missing_key_partial_without_routing_calls(trip):
    req,catalog,raw=trip
    s=RoutingSession(RoutingSettings(''),transport=lambda *a:pytest.fail('network'))
    result=plan_trip_with_routing(RoutingRequest(schema_version='routing-v1',trip=req,travel_mode='car'),
        routing_session=s,catalog=catalog,settings=Settings('synthetic'),transport=lambda *a:json.dumps(raw))
    assert result.result.status=='partial' and result.routing_requests==0
    assert result.legs[0].unknown_reason=='MISSING_KEY'
    assert 'UNKNOWN_ROUTING' in [i.code for i in result.result.schedule_check.issues]
    assert result.legs[0].distance_m is None


def test_envelope_requires_explicit_mode_and_old_models_unchanged(trip):
    req,_,_=trip
    with pytest.raises(ValidationError):
        RoutingRequest(schema_version='routing-v1',trip=req)
    assert 'travel_mode' not in req.model_dump()
    assert TripRequest.model_validate_json(req.model_dump_json())==req


def test_loader_only_routing_field(tmp_path,monkeypatch):
    path=tmp_path/'.env'
    path.write_text('ORS_API_KEY=synthetic\nGEMINI_API_KEY=unused\n')
    monkeypatch.delenv('ORS_API_KEY',raising=False)
    monkeypatch.setenv('GEMINI_API_KEY','synthetic-existing-env')
    assert load_routing_settings(path).api_key=='synthetic'
    assert __import__('os').environ['GEMINI_API_KEY']=='synthetic-existing-env'

def test_exhausted_repairs_never_publish_rejected_legs(trip):
    req,catalog,raw=trip
    s=RoutingSession(RoutingSettings('test'),transport=lambda *a:response())
    out=plan_trip_with_routing(RoutingRequest(schema_version='routing-v1',trip=req,travel_mode='walking'),
        routing_session=s,catalog=catalog,settings=Settings('synthetic'),transport=lambda *a:json.dumps(raw))
    assert out.result.status=='service_error'
    assert out.result.metadata.attempts==3 and out.legs==[] and s.calls==1


def test_bus_money_cannot_leak_into_taxi(trip):
    req,catalog,raw=trip
    raw['days'][0]['activities'][1].update(start_time='11:50',end_time='12:50')
    bus=next(b for b in catalog._cost_bases if b.category=='transport')
    assert bus.amount_kzt==240
    for transfer in raw['days'][0]['transfers']:
        transfer['cost_basis_ids']=[bus.basis_id]
    out=plan_trip_with_routing(RoutingRequest(schema_version='routing-v1',trip=req,travel_mode='taxi'),
        routing_session=RoutingSession(RoutingSettings('test'),transport=lambda *a:response()),
        catalog=catalog,settings=Settings('synthetic'),transport=lambda *a:json.dumps(raw))
    assert out.result.status=='partial'
    assert all(t.cost_basis_ids==[] for d in out.result.itinerary for t in d.transfers)
    assert all(i.amount_kzt is None for i in out.result.budget.items if i.category=='transport')
    assert out.result.metadata.prompt_version=='gemini-trip-routing-budget-v2'


def test_http_success_and_malformed_body(monkeypatch):
    bodies=iter([json.dumps(response()).encode(),b'not json',b'x'*1_000_001])
    class Reply:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def read(self,limit):
            assert limit==1_000_001
            return next(bodies)
    class Opener:
        def open(self,request,timeout):
            assert json.loads(request.data)['radiuses']==[100,100]
            return Reply()
    monkeypatch.setattr('src.routing.provider.build_opener',lambda *a:Opener())
    assert http_transport(RoutingSettings('test'),'foot-walking',[])==response()
    for _ in range(2):
        with pytest.raises(RoutingError,match='INVALID_RESPONSE'):
            http_transport(RoutingSettings('test'),'foot-walking',[])


def test_changed_departure_reuses_static_data_but_recomputes_times(trip):
    _,catalog,raw=trip
    ctx=RoutingContext('car',RoutingSession(RoutingSettings('test'),transport=lambda *a:response()))
    ctx.resolve(PlanDraft.model_validate(raw),catalog.search())
    first=ctx.legs[0]
    raw['days'][0]['activities'][0].update(start_time='10:20',end_time='11:50')
    ctx.resolve(PlanDraft.model_validate(raw),catalog.search())
    assert ctx.session.calls==1
    assert ctx.legs[0].departure_at-first.departure_at==timedelta(minutes=20)
    assert ctx.legs[0].arrival_at-first.arrival_at==timedelta(minutes=20)


def test_smoke_missing_key_saves_safe_evidence(tmp_path,monkeypatch,capsys):
    from src.routing import __main__ as cli
    monkeypatch.setattr(cli,'load_routing_settings',lambda:RoutingSettings(''))
    target=tmp_path/'smoke.json'
    assert cli.smoke(target)==1
    saved=json.loads(target.read_text(encoding='utf-8'))
    assert saved['http_calls']==0 and saved['gemini_calls']==0
    assert len(saved['rows'])==4
    assert all(r['unknown_reason']=='MISSING_KEY' for r in saved['rows'])
    assert 'api_key' not in target.read_text(encoding='utf-8').lower()


def test_new_envelope_rejects_corrupt_known_estimates(trip):
    _,catalog,raw=trip
    ctx=RoutingContext('walking',RoutingSession(RoutingSettings('test'),transport=lambda *a:response()))
    ctx.resolve(PlanDraft.model_validate(raw),catalog.search())
    from src.routing.models import RoutingLeg
    bad=ctx.legs[0].model_dump()
    bad['required_minutes']=0
    with pytest.raises(ValidationError): RoutingLeg.model_validate(bad)

@pytest.mark.parametrize('status,ors_code,expected', [
    (404,2010,'POINT_NOT_FOUND'), (404,2009,'NO_ROUTE'), (404,None,'HTTP_NOT_FOUND'),
    (400,2003,'ROUTE_REJECTED'), (403,2010,'ACCESS_DENIED'),
    (429,2009,'QUOTA_EXCEEDED'), (500,2009,'API_ERROR'),
])
def test_http_and_ors_diagnostics_separate(monkeypatch,status,ors_code,expected):
    body=json.dumps({'error':{'code':ors_code,'message':'synthetic-secret'},
                     'Authorization':'synthetic-secret'}).encode()
    class Opener:
        def open(self,*args,**kwargs):
            raise HTTPError(ENDPOINT,status,'synthetic-secret',{'Authorization':'synthetic-secret'},io.BytesIO(body))
    monkeypatch.setattr('src.routing.provider.build_opener',lambda *a:Opener())
    with pytest.raises(RoutingError) as caught:
        http_transport(RoutingSettings('synthetic-secret'),'driving-car',[])
    err=caught.value
    assert err.code==expected
    assert err.diagnostic()=={'http_status':status,'provider_error_code':ors_code}
    assert 'synthetic-secret' not in str(err) and 'synthetic-secret' not in repr(err.__dict__)
    assert set(err.__dict__)=={'code','http_status','provider_error_code'}


@pytest.mark.parametrize('body', [b'not JSON synthetic-secret',b'x'*1_000_001,
    b'{"error":{"code":"2010","message":"synthetic-secret"}}',
    b'{"error":{"code":true}}',b'{"error":{"code":-1}}',
    b'{"error":{"code":2147483648}}',b'{"error":[]}'])
def test_untrusted_error_payload_never_retained(monkeypatch,body):
    class Opener:
        def open(self,*args,**kwargs):
            raise HTTPError(ENDPOINT,404,'synthetic-secret',{},io.BytesIO(body))
    monkeypatch.setattr('src.routing.provider.build_opener',lambda *a:Opener())
    with pytest.raises(RoutingError) as caught:
        http_transport(RoutingSettings('synthetic-secret'),'driving-car',[])
    assert caught.value.diagnostic()=={'http_status':404,'provider_error_code':None}
    assert caught.value.code=='HTTP_NOT_FOUND'
    assert 'synthetic-secret' not in repr(caught.value.__dict__)


def test_diagnostic_survives_cache_and_serialized_leg(trip):
    _,catalog,raw=trip
    def provider(*args):
        raise RoutingError('POINT_NOT_FOUND',http_status=404,provider_error_code=2010)
    session=RoutingSession(RoutingSettings('test'),transport=provider)
    ctx=RoutingContext('car',session)
    for _ in range(2):
        ctx.resolve(PlanDraft.model_validate(raw),catalog.search())
        assert ctx.legs[0].http_status==404 and ctx.legs[0].provider_error_code==2010
        assert ctx.legs[0].unknown_reason=='POINT_NOT_FOUND'
        assert 'synthetic-secret' not in ctx.legs[0].model_dump_json()
    assert session.calls==1

def test_followup_evidence_budget_and_original_smoke_immutable():
    import hashlib
    first=ROOT/'docs/routing-evidence/20261212T174854Z-smoke.json'
    assert hashlib.sha256(first.read_bytes()).hexdigest()=='6aea7dbe8030c2563b2024cef34f8675bcd6b6879b750a9249ac254a1d8fa059'
    result=json.loads((ROOT/'docs/routing-evidence/20261212-driving-followup.json').read_text(encoding='utf-8'))
    points=json.loads((ROOT/'docs/routing-evidence/20261212-driving-access-points.json').read_text(encoding='utf-8'))
    assert result['additional_http_calls']==2 and result['gemini_calls']==0
    assert len(result['attempts'])==2
    assert all(a['profile']=='driving-car' and a['radiuses_m']==[100,100] for a in result['attempts'])
    assert result['attempts'][0]['http_status']==404
    assert result['attempts'][0]['provider_error_code']==2010
    assert result['attempts'][1]['points']==points['points']
    catalogue={p.place_id:p for p in load_catalog().search().places}
    for obj in result['attempts'][0]['points']:
        assert obj['coordinates']==catalogue[obj['place_id']].coordinates.model_dump()
    for point in points['points']:
        assert point['coordinates'] != catalogue[point['place_id']].coordinates.model_dump()
        assert point['sources'][0]['node_id']>0 and 'checked_at' in point['sources'][0]
