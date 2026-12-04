"""Evaluation mechanics only; no Gemini, .env or webpage access."""

import csv
import json
import shutil

import pytest

from eval.baseline import build_baseline
from eval.runner import SUITE, checks, load_suite, read, run, summarize, verdicts
from src.ai.gemini import PlannerError, Settings
from src.contracts.models import TripRequest


def test_frozen_inputs_and_tamper_detection(tmp_path):
    cases, catalog, _ = load_suite()
    requests = [TripRequest.model_validate(c["request"]) for c in cases]
    assert len(cases) == 10
    assert {(r.end_date - r.start_date).days + 1 for r in requests} == {1, 2, 3}
    assert len({r.budget_kzt for r in requests}) >= 5
    assert set(i for r in requests for i in r.interests) == {"culture", "history", "nature", "food", "walking"}
    assert all(catalog.search(interests=r.interests, start_date=r.start_date,
                              end_date=r.end_date).places for r in requests)
    copy = tmp_path / "suite"
    shutil.copytree(SUITE, copy)
    with (copy / "requests.json").open("a") as handle:
        handle.write(" ")
    with pytest.raises(ValueError, match="changed"):
        load_suite(copy)


def test_baseline_deterministic_shared_checks():
    cases, catalog, _ = load_suite()
    for case in cases:
        request = TripRequest.model_validate(case["request"])
        selection = catalog.search(interests=request.interests, start_date=request.start_date,
                                   end_date=request.end_date)
        draft = build_baseline(request, selection)
        assert draft == build_baseline(request, selection)
        if draft:
            schedule, budget = checks(request, draft, selection)
            assert schedule.status != "invalid"
            assert budget.budget_status != "within_budget"
            assert any(item.amount_kzt is None for item in budget.items)
            ids = [a.place_id for d in draft.days for a in d.activities if a.kind == "visit"]
            assert len(ids) == len(set(ids))


def test_baseline_runs_are_new_and_ratings_blank(tmp_path, monkeypatch):
    import eval.runner as runner
    monkeypatch.setattr(runner, "load_settings", lambda: pytest.fail("Offline run read settings"))
    first = run("baseline", runs=tmp_path)
    original = (first / "q09" / "outcome.json").read_bytes()
    second = run("baseline", runs=tmp_path)
    assert first != second
    assert (first / "q09" / "outcome.json").read_bytes() == original
    report = summarize(first)
    assert report["denominator"] == 10 and report["full_success"] == 0
    assert report["human"]["interests"]["mean"] is None
    assert report["human"]["pace"]["filled"] == 0
    assert report["facts"]["pending"] == report["facts"]["total"] > 0
    for case in load_suite()[0]:
        outcome = read(first / case["id"] / "outcome.json")
        assert outcome["generations"] == 0 and outcome["model"] is None


@pytest.mark.parametrize("code", ["QUOTA_EXHAUSTED", "ACCESS_DENIED", "SERVICE_UNAVAILABLE"])
def test_api_errors_persist_without_exception_secrets(tmp_path, code):
    def provider(*_):
        raise PlannerError(code)
    target = run("ai", runs=tmp_path, settings=Settings("synthetic-secret"), transport=provider)
    for case in load_suite()[0]:
        folder = target / case["id"]
        outcome = read(folder / "outcome.json")
        assert outcome["status"] == "service_error"
        if case["id"] == "q10":
            assert outcome["errors"] == ["INSUFFICIENT_CATALOG_COVERAGE"]
            assert outcome["generations"] == 0
            assert not list(folder.glob("generation-*.json"))
            continue
        assert outcome["errors"] == [code] and outcome["generations"] == 1
        assert read(folder / "generation-01.json")["error"] == code
    assert summarize(target)["full_success"] == 0
    assert not any("synthetic-secret" in p.read_text(encoding="utf-8-sig")
                   for p in target.rglob("*") if p.is_file())


def test_invalid_responses_preserve_all_generations(tmp_path):
    target = run("ai", runs=tmp_path, settings=Settings("secret-for-test"),
                 transport=lambda *_: "invalid secret-for-test")
    for case in load_suite()[0]:
        folder = target / case["id"]
        if case["id"] == "q10":
            assert not list(folder.glob("generation-*.json"))
            assert read(folder / "outcome.json")["generations"] == 0
            assert read(folder / "outcome.json")["errors"] == ["INSUFFICIENT_CATALOG_COVERAGE"]
            continue
        assert len(list(folder.glob("generation-*.json"))) == 3
        assert read(folder / "outcome.json")["generations"] == 3
        assert read(folder / "generation-01.json")["raw"] == "invalid [REDACTED]"


def test_valid_offline_ai_is_partial_and_captures_checks(tmp_path):
    def provider(settings, prompt, schema):
        # Select the corresponding frozen request from the prompt payload.
        for case in load_suite()[0]:
            request = TripRequest.model_validate(case["request"])
            if json.dumps(case["request"], ensure_ascii=False) in prompt:
                _, catalog, _ = load_suite()
                selection = catalog.search(interests=request.interests,
                    start_date=request.start_date, end_date=request.end_date)
                draft = build_baseline(request, selection)
                return draft.model_dump_json() if draft else "{}"
        raise AssertionError("Request not found")
    target = run("ai", runs=tmp_path, settings=Settings("offline-token"), transport=provider)
    result = read(target / "q01" / "outcome.json")
    assert result["status"] == "partial", result
    assert result["checks"]["budget"] == "unknown"
    assert read(target / "q01" / "generation-01.json")["schedule"]["status"] == "unknown"
    assert result["checks"]["source_links"] == "pass"


def test_hours_budget_and_links_are_separate():
    cases, catalog, _ = load_suite()
    request = TripRequest.model_validate(cases[0]["request"])
    selection = catalog.search(interests=request.interests, start_date=request.start_date,
                               end_date=request.end_date)
    draft = build_baseline(request, selection)
    schedule, budget = checks(request, draft, selection)
    bad_sources = [s.model_copy(update={"url": "https://example.invalid/wrong"}) for s in selection.sources]
    values = verdicts(request, draft, schedule, budget, selection, bad_sources)
    assert values["source_links"] == "fail" and not values["full_success"]
    assert values["dates"] == "pass" and values["budget"] == "unknown"
    wrong = draft.model_copy(deep=True)
    other = next(p for p in selection.places if p.place_id != wrong.days[0].activities[0].place_id)
    wrong.days[0].activities[0].source_ids = other.fact_source_ids["name"]
    assert verdicts(request, wrong, schedule, budget, selection, selection.sources)["source_links"] == "fail"
    short = draft.model_copy(deep=True)
    known = next(p for p in selection.places if p.opening_hours and
                 p.opening_hours.weekly.get("mon"))
    short.days[0].activities[0].place_id = known.place_id
    short.days[0].activities[0].start_time = "00:00"
    short.days[0].activities[0].end_time = "00:01"
    schedule, budget = checks(request, short, selection)
    assert verdicts(request, short, schedule, budget, selection, selection.sources)["known_hours"] == "fail"


def test_missing_settings_is_recorded_for_every_request(tmp_path, monkeypatch):
    import eval.runner as runner
    def missing():
        raise PlannerError("MISSING_API_KEY")
    monkeypatch.setattr(runner, "load_settings", missing)
    target = run("ai", runs=tmp_path)
    for case in load_suite()[0]:
        outcome = read(target / case["id"] / "outcome.json")
        assert outcome["errors"] == ["MISSING_API_KEY"]
        assert outcome["generations"] == 0
    assert summarize(target)["checks"]["budget"]["not_evaluated"] == 10


def test_known_budget_excess_and_no_plan_remain_failures(tmp_path):
    target = run("baseline", runs=tmp_path)
    cheap = read(target / "q09" / "outcome.json")
    assert cheap["status"] == "rejected"
    assert "OVER_BUDGET" in cheap["errors"]
    assert cheap["checks"]["budget"] == "over_budget"
    assert cheap["checks"]["unknown_costs"]
    sparse = read(target / "q10" / "outcome.json")
    assert sparse["status"] == "no_plan" and sparse["draft"] is None
    assert not sparse["checks"]["full_success"]


def test_fact_reviews_and_scores_are_validated(tmp_path):
    target = run("baseline", runs=tmp_path)
    path = target / "facts.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields, rows = reader.fieldnames, list(reader)
    rows[0].update(verdict="supported", reviewer="test-reviewer", reviewed_at="2026-12-02T12:00:00+05:00",
                   evidence="Synthetic unit-test evidence; not a real webpage review")
    def save():
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    save()
    report = summarize(target)
    assert report["facts"]["supported"] == 1
    assert report["facts"]["support_rate"] == 1 / len(rows)
    assert not report["facts"]["complete"]
    rows.pop()
    save()
    with pytest.raises(ValueError, match="inventory changed"):
        summarize(target)


def test_arithmetic_failure_is_not_success():
    cases, catalog, _ = load_suite()
    request = TripRequest.model_validate(cases[0]["request"])
    selection = catalog.search(interests=request.interests, start_date=request.start_date,
                               end_date=request.end_date)
    draft = build_baseline(request, selection)
    schedule, budget = checks(request, draft, selection)
    broken = budget.model_copy(update={"known_subtotal_kzt": budget.known_subtotal_kzt + 1})
    assert verdicts(request, draft, schedule, broken, selection, selection.sources)["arithmetic"] == "fail"
