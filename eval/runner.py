"""Append-only evaluation runs; standard library plus existing project modules."""

import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import time
import uuid

from src.ai.gemini import (MODEL, PlannerError, gemini_transport, load_settings,
                           validate_draft)
from src.budget import calculate_budget
from src.catalog import load_catalog
from src.contracts.models import TripRequest
from src.planner.service import plan_trip, PROMPT_VERSION
from src.schedule import check_schedule
from .baseline import build_baseline, VERSION

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "eval" / "suite-v1"
DATA_FILES = ("places.json", "sources.json", "cost-bases.json", "cost-basis-sources.json")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_suite(root=SUITE):
    manifest = read(root / "manifest.json")
    for name, expected in manifest["sha256"].items():
        if digest((root / name).read_bytes()) != expected:
            raise ValueError(f"Frozen suite changed: {name}")
    cases = read(root / "requests.json")
    if len(cases) != 10 or len({c["id"] for c in cases}) != 10:
        raise ValueError("Expected ten distinct fixed cases")
    for case in cases:
        TripRequest.model_validate(case["request"])
    catalog = load_catalog(root / "catalog")
    if catalog.version != manifest["catalog_version"]:
        raise ValueError("Catalogue version mismatch")
    return cases, catalog, manifest


def checks(request, draft, selection):
    schedule = check_schedule(request, draft, selection)
    budget = calculate_budget(request, draft,
                              [p.entry_price for p in selection.places] + list(selection.cost_bases))
    return schedule, budget


def verdicts(request, draft, schedule, budget, selection, sources):
    if draft is None:
        return dict(dates="not_evaluated", known_hours="not_evaluated", unknown_hours=[], unknown_transfers=[],
                    schedule="not_evaluated", budget="not_evaluated", unknown_costs=[],
                    source_links="not_evaluated", arithmetic="not_evaluated", full_success=False)
    issues = schedule.issues
    unknown_hours = [i.model_dump(mode="json") for i in issues if i.code == "UNKNOWN_OPENING_HOURS"]
    hours_bad = any(i.code in {"OUTSIDE_OPENING_HOURS", "UNKNOWN_PLACE"} for i in issues)
    registry = {s.source_id: s for s in selection.sources}
    supplied = {s.source_id: s for s in sources}
    refs = {sid for d in draft.days for a in d.activities for sid in a.source_ids}
    refs.update(sid for item in budget.items for sid in item.source_ids)
    links_ok = refs <= supplied.keys() and all(
        sid in registry and str(s.url) == str(registry[sid].url) for sid, s in supplied.items())
    places = {p.place_id: p for p in selection.places}
    bases = {b.basis_id: b for b in [p.entry_price for p in selection.places] + list(selection.cost_bases)}
    for day in draft.days:
        for activity in day.activities:
            entities = set(activity.cost_basis_ids)
            if activity.place_id in places:
                place = places[activity.place_id]
                entities.update((place.place_id, place.entry_price.basis_id))
                links_ok &= bool(set(activity.source_ids) & set(place.fact_source_ids.get("name", [])))
            for sid in activity.source_ids:
                links_ok &= sid in registry and any(f.entity_id in entities for f in registry[sid].supports)
    for item in budget.items:
        if item.source_ids:
            links_ok &= item.basis_id in bases and set(item.source_ids) <= set(bases[item.basis_id].source_ids)
    dates_ok = ([d.date for d in draft.days] ==
                [request.start_date + timedelta(days=i)
                 for i in range((request.end_date - request.start_date).days + 1)])
    arithmetic = (sum(i.amount_kzt for i in budget.items if i.amount_kzt is not None)
                  == budget.known_subtotal_kzt and all(
                      i.amount_kzt is None or i.amount_kzt == i.quantity * i.unit_amount_kzt
                      for i in budget.items))
    if not budget.unknown_cost_item_ids:
        arithmetic &= (budget.total_estimate_kzt == budget.known_subtotal_kzt
                       and budget.remaining_kzt == request.budget_kzt - budget.total_estimate_kzt)
    hours = "fail" if hours_bad else "unknown" if unknown_hours else "pass"
    return dict(dates="pass" if dates_ok else "fail", known_hours=hours, unknown_hours=unknown_hours,
                unknown_transfers=[i.model_dump(mode="json") for i in issues if i.code == "UNKNOWN_TRANSFER_TIME"],
                schedule=schedule.status, budget=budget.budget_status,
                unknown_costs=budget.unknown_cost_item_ids,
                source_links="pass" if links_ok else "fail",
                arithmetic="pass" if arithmetic else "fail",
                full_success=bool(dates_ok and schedule.status == "valid" and hours == "pass"
                                  and budget.budget_status == "within_budget" and links_ok and arithmetic))


FACT_FIELDS = ["case_id", "claim_id", "entity_id", "field", "claim", "source_id", "url",
               "catalog_checked_at", "verdict", "reviewer", "reviewed_at", "evidence", "notes"]
RATING_FIELDS = ["case_id", "interests", "pace", "unscorable_reason", "notes"]


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def fact_rows(case_id, outcome, selection):
    """Inventory actual displayed catalogue claims; no webpage verdict inferred."""
    claims = {}
    places = {p.place_id: p for p in selection.places}
    for day in (outcome.get("draft") or {}).get("days", []):
        for activity in day["activities"]:
            place = places.get(activity["place_id"])
            if place:
                claims[(place.place_id, "name")] = (place.name, place.fact_source_ids["name"])
                if place.opening_hours:
                    claims[(place.place_id, "opening_hours")] = (
                        place.opening_hours.model_dump_json(), place.opening_hours.source_ids)
    budget = outcome.get("budget") or {}
    for item in budget.get("items", []):
        if item["kind"] == "published_price":
            claims[(item["basis_id"], "amount_kzt")] = (str(item["unit_amount_kzt"]), item["source_ids"])
    registry = {s.source_id: s for s in selection.sources}
    for index, ((entity, field), (value, refs)) in enumerate(sorted(claims.items()), 1):
        # One claim has one adjudicated row; alternatives retained in notes.
        source = registry.get(refs[0]) if refs else None
        yield dict(case_id=case_id, claim_id=f"{case_id}-f{index}", entity_id=entity,
                   field=field, claim=value, source_id=source.source_id if source else "",
                   url=str(source.url) if source else "",
                   catalog_checked_at=source.checked_at.isoformat() if source else "",
                   verdict="pending", reviewer="", reviewed_at="", evidence="",
                   notes="Other source IDs: " + ", ".join(refs[1:]))


def run(mode, *, suite=SUITE, runs=None, settings=None, transport=None):
    cases, catalog, manifest = load_suite(suite)
    if mode not in {"baseline", "ai"}:
        raise ValueError("Unsupported mode")
    runs = runs or ROOT / "eval" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + mode + "-" + uuid.uuid4().hex[:8]
    target = runs / run_id
    target.mkdir()
    code_files = sorted([*ROOT.glob("src/**/*.py"), *ROOT.glob("eval/*.py"),
                         ROOT / "requirements.txt", ROOT / "requirements-dev.txt"])
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    dump(target / "manifest.json", dict(
        run_id=run_id, mode=mode, suite_manifest=manifest, suite_manifest_sha256=digest((suite / "manifest.json").read_bytes()),
        model=MODEL if mode == "ai" else None, prompt_version=PROMPT_VERSION if mode == "ai" else VERSION,
        code_commit=revision.stdout.strip() if revision.returncode == 0 else None,
        code_sha256={str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in code_files},
        python=platform.python_version(), packages={name: importlib.metadata.version(name)
        for name in ("pydantic", "google-genai", "python-dotenv")},
        provider_parameters={"max_output_tokens": 6000, "sdk_attempts": 1, "max_generations": 3,
                             "timeout_seconds": 45, "temperature": "provider_default", "seed": None}
        if mode == "ai" else None))
    for path in code_files:
        saved = target / "code" / path.relative_to(ROOT)
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, saved)
    all_facts = []
    rating_rows = []
    for case in cases:
        folder = target / case["id"]
        folder.mkdir()
        dump(folder / "request.json", case)
        request = TripRequest.model_validate(case["request"])
        selection = catalog.search(interests=request.interests, start_date=request.start_date,
                                   end_date=request.end_date)
        events = []
        started = time.monotonic()
        draft = schedule = budget = None
        sources = selection.sources

        def record(event):
            events.append(event)
            dump(folder / f"generation-{len(events):02}.json", event)

        def observed(provider_settings, prompt, schema):
            began = time.monotonic()
            event = {"number": len(events) + 1, "prompt": prompt, "schema": schema,
                     "raw": None, "error": None}
            try:
                raw = (transport or gemini_transport)(provider_settings, prompt, schema)
                event["raw"] = raw.replace(provider_settings.api_key, "[REDACTED]")
                try:
                    candidate = validate_draft(raw, request, selection, defer_schedule=True)
                    sc, bc = checks(request, candidate, selection)
                    event.update(draft=candidate.model_dump(mode="json"),
                                 schedule=sc.model_dump(mode="json"), budget=bc.model_dump(mode="json"))
                except PlannerError as exc:
                    event["validation_error"] = exc.code
                return raw
            except PlannerError as exc:
                event["error"] = exc.code
                raise
            except Exception:
                event["error"] = "SERVICE_UNAVAILABLE"
                raise PlannerError("SERVICE_UNAVAILABLE") from None
            finally:
                event["duration_seconds"] = time.monotonic() - began
                # No settings/exception repr; redact the exact key in any nested text.
                safe = json.loads(json.dumps(event, ensure_ascii=False).replace(
                    provider_settings.api_key, "[REDACTED]"))
                record(safe)

        try:
            if mode == "baseline":
                draft = build_baseline(request, selection)
                if draft is None:
                    status, errors = "no_plan", ["BASELINE_NO_VISITS_FOR_ALL_DAYS"]
                else:
                    schedule, budget = checks(request, draft, selection)
                    status = ("rejected" if schedule.status == "invalid" or budget.budget_status == "over_budget"
                              else "ok" if schedule.status == "valid" and budget.budget_status == "within_budget" else "partial")
                    errors = ([i.code for i in schedule.issues if i.code not in
                               {"UNKNOWN_OPENING_HOURS", "UNKNOWN_TRANSFER_TIME"}]
                              + (["OVER_BUDGET"] if budget.budget_status == "over_budget" else []))
            else:
                active = settings if settings is not None else load_settings()
                result = plan_trip(request, catalog=catalog, settings=active, transport=observed)
                dump(folder / "trip-result.json", result.model_dump(mode="json"))
                status, errors = result.status, [e.code for e in result.errors]
                if result.itinerary:
                    from src.contracts.models import PlanDraft
                    # Remove result-only fields without altering the retained TripResult.
                    days = []
                    for day in result.itinerary:
                        value = day.model_dump(mode="json", exclude={"known_subtotal_kzt", "total_estimate_kzt"})
                        value["activities"] = [a.model_dump(mode="json", exclude={"place_name", "cost_item_ids", "address", "coordinates"}) for a in day.activities]
                        days.append(value)
                    draft = PlanDraft.model_validate({"days": days, "assumptions": []})
                    schedule, budget, sources = result.schedule_check, result.budget, result.sources
        except PlannerError as exc:
            status, errors = "service_error", [exc.code]
        except Exception:
            status, errors = "evaluation_error", ["EVALUATION_EXCEPTION"]
            draft = schedule = budget = None
        daily_costs = []
        if draft is not None:
            for day in draft.days:
                items = [i for i in budget.items if i.date == day.date]
                daily_costs.append(dict(date=day.date.isoformat(),
                    known_subtotal_kzt=sum(i.amount_kzt for i in items if i.amount_kzt is not None),
                    total_estimate_kzt=None if any(i.amount_kzt is None for i in items)
                    else sum(i.amount_kzt for i in items)))
        outcome = dict(case_id=case["id"], request=case["request"], mode=mode,
                       catalog_version=catalog.version, model=MODEL if mode == "ai" else None,
                       prompt_version=PROMPT_VERSION if mode == "ai" else VERSION,
                       status=status, errors=errors, generations=len(events), duration_seconds=time.monotonic() - started,
                       draft=draft.model_dump(mode="json") if draft else None,
                       schedule=schedule.model_dump(mode="json") if schedule else None,
                       budget=budget.model_dump(mode="json") if budget else None,
                       daily_costs=daily_costs,
                       sources=[s.model_dump(mode="json") for s in sources],
                       checks=verdicts(request, draft, schedule, budget, selection, sources))
        if mode == "ai" and draft is not None:
            actual_days = [{"date": d.date.isoformat(), "known_subtotal_kzt": d.known_subtotal_kzt,
                            "total_estimate_kzt": d.total_estimate_kzt} for d in result.itinerary]
            if actual_days != daily_costs:
                outcome["checks"]["arithmetic"] = "fail"
                outcome["checks"]["full_success"] = False
        dump(folder / "outcome.json", outcome)
        all_facts.extend(fact_rows(case["id"], outcome, selection))
        rating_rows.append(dict(case_id=case["id"], interests="", pace="", unscorable_reason="", notes=""))
    write_csv(target / "facts.csv", FACT_FIELDS, all_facts)
    dump(target / "facts-inventory.json", all_facts)
    for reviewer in ("ernur", "rakhat"):
        write_csv(target / f"ratings-{reviewer}.csv", RATING_FIELDS, rating_rows)
    dump(target / "completed.json", {"cases": len(cases)})
    return target


def summarize(target):
    cases, _, _ = load_suite()
    outcomes = [read(target / c["id"] / "outcome.json") if (target / c["id"] / "outcome.json").exists()
                else {"status": "missing", "checks": verdicts(None, None, None, None, None, None)} for c in cases]
    counts = lambda key, value: sum(o["checks"].get(key) == value for o in outcomes)
    result = {"run": target.name, "completed": (target / "completed.json").exists(), "denominator": 10,
              "full_success": counts("full_success", True),
              "generations": sum(o.get("generations", 0) for o in outcomes),
              "errors": [dict(case_id=c["id"], errors=o.get("errors", []))
                         for c, o in zip(cases, outcomes) if o.get("errors")],
              "statuses": {s: sum(o["status"] == s for o in outcomes) for s in sorted({o["status"] for o in outcomes})},
              "checks": {key: {v: counts(key, v) for v in values} for key, values in {
                  "dates": ["pass", "fail", "not_evaluated"], "known_hours": ["pass", "fail", "unknown", "not_evaluated"],
                  "budget": ["within_budget", "over_budget", "unknown", "not_evaluated"],
                  "source_links": ["pass", "fail", "not_evaluated"], "arithmetic": ["pass", "fail", "not_evaluated"]}.items()}}
    ratings = {}
    for reviewer in ("ernur", "rakhat"):
        rating_path = target / f"ratings-{reviewer}.csv"
        if rating_path.exists():
            with rating_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        else:
            rows = [dict(case_id=c["id"], interests="", pace="") for c in cases]
        if len(rows) != 10 or {r["case_id"] for r in rows} != {c["id"] for c in cases}:
            raise ValueError("Ratings must retain all ten case IDs")
        ratings[reviewer] = {r["case_id"]: r for r in rows}
    result["human"] = {}
    for dimension in ("interests", "pace"):
        values = []
        differences = []
        for case in cases:
            pair = [ratings[r][case["id"]][dimension] for r in ratings]
            for value in pair:
                if value and value not in {"1", "2", "3", "4", "5"}:
                    raise ValueError("Human scores must be blank or integer 1–5")
            values.extend(int(v) for v in pair if v)
            if all(pair) and pair[0] != pair[1]:
                differences.append({"case_id": case["id"], "ernur": int(pair[0]), "rakhat": int(pair[1])})
        result["human"][dimension] = dict(filled=len(values), expected=20,
            mean=sum(values) / len(values) if values else None,
            complete=len(values) == 20, disagreements=differences)
    facts = []
    if (target / "facts.csv").exists():
        with (target / "facts.csv").open(encoding="utf-8-sig", newline="") as handle:
            facts = list(csv.DictReader(handle))
        inventory = read(target / "facts-inventory.json")
        immutable_fields = FACT_FIELDS[:8]
        if [{k: f[k] for k in immutable_fields} for f in facts] != [
                {k: f[k] for k in immutable_fields} for f in inventory]:
            raise ValueError("Fact inventory changed; do not remove or rewrite claims")
    if len({f["claim_id"] for f in facts}) != len(facts):
        raise ValueError("Fact claim IDs must be unique")
    allowed = {"pending", "supported", "unsupported", "unverifiable"}
    for fact in facts:
        if fact["verdict"] not in allowed:
            raise ValueError("Unknown fact verdict")
        if fact["verdict"] != "pending" and not all(fact[k].strip() for k in ("reviewer", "reviewed_at", "evidence")):
            raise ValueError("Fact verdict needs reviewer, timestamp and evidence/access failure")
    supported = sum(f["verdict"] == "supported" for f in facts)
    result["facts"] = dict(total=len(facts), supported=supported,
        pending=sum(f["verdict"] == "pending" for f in facts),
        unverifiable=sum(f["verdict"] == "unverifiable" for f in facts),
        unsupported=sum(f["verdict"] == "unsupported" for f in facts),
        support_rate=supported / len(facts) if facts else None,
        complete=bool(facts) and not any(f["verdict"] == "pending" for f in facts))
    result["boundary_cases"] = {c["id"]: {"group": c["group"], "status": o["status"],
        "refusal_correctness": "pending_manual_review"} for c, o in zip(cases, outcomes) if c["group"] != "ordinary"}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify")
    run_parser = sub.add_parser("run")
    run_parser.add_argument("mode", choices=["baseline", "ai"])
    run_parser.add_argument("--live", action="store_true", help="Explicitly enable network Gemini calls")
    summary = sub.add_parser("metrics")
    summary.add_argument("run", type=Path)
    args = parser.parse_args()
    if args.command == "verify":
        cases, catalog, _ = load_suite()
        print(json.dumps({"cases": len(cases), "catalog_version": catalog.version}))
    elif args.command == "run":
        if args.mode == "ai" and not args.live:
            parser.error("AI requires --live; baseline/verify never load settings or use the network")
        print(run(args.mode))
    else:
        print(json.dumps(summarize(args.run), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
