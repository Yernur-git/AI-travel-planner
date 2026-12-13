"""Catalogue, generation and deterministic checks behind the UI boundary."""

from collections.abc import Callable
import json

from pydantic import ValidationError

from src.ai.gemini import (
    PlannerError, Settings, gemini_transport, generate, load_settings,
)
from src.ai.planning import UNKNOWN_CODES
from src.budget import calculate_budget
from src.catalog import Catalog, CatalogError, load_catalog
from src.contracts.models import (
    SCHEMA_VERSION, BudgetSummary, Issue, Notice, PlanDraft, ResultActivity,
    ResultDay, ResultError, ResultMetadata, ScheduleCheck, TripRequest, TripResult,
)
from src.schedule import check_schedule
from src.schedule.availability import schedule_feedback

PROMPT_VERSION = "gemini-trip-service-actionable-budget-v4"
ROUTING_PROMPT_VERSION = "gemini-trip-routing-budget-v2"


def _assemble(request, selection, draft: PlanDraft, schedule: ScheduleCheck,
              budget: BudgetSummary, metadata: ResultMetadata) -> TripResult:
    places = {place.place_id: place for place in selection.places}
    days = []
    used_sources = set()
    for day in draft.days:
        items = [item for item in budget.items if item.date == day.date]
        activities = []
        for activity in day.activities:
            place = places.get(activity.place_id)
            source_ids = list(dict.fromkeys(activity.source_ids + (
                [sid for refs in place.fact_source_ids.values() for sid in refs]
                + (place.opening_hours.source_ids if place.opening_hours else [])
                if place else []
            )))
            used_sources.update(source_ids)
            activities.append(ResultActivity(
                **activity.model_dump(exclude={"source_ids"}), source_ids=source_ids,
                place_name=place.name if place else None,
                address=place.address if place else None,
                coordinates=place.coordinates if place else None,
                cost_item_ids=[item.cost_item_id for item in items
                               if item.activity_id == activity.activity_id],
            ))
        for item in items:
            used_sources.update(item.source_ids)
        subtotal = sum(item.amount_kzt for item in items if item.amount_kzt is not None)
        days.append(ResultDay(
            date=day.date, activities=activities, transfers=day.transfers,
            known_subtotal_kzt=subtotal,
            total_estimate_kzt=None if any(item.amount_kzt is None for item in items) else subtotal,
        ))
    sources = [source for source in selection.sources if source.source_id in used_sources]
    if used_sources != {source.source_id for source in sources}:
        raise CatalogError("Result references an absent source")
    complete = schedule.status == "valid" and budget.budget_status == "within_budget"
    warnings = [Notice(code="CATALOG_SNAPSHOT", message=(
        "Каталог является снимком: будущие цены и часы работы не гарантированы."
    ))]
    warnings.append(Notice(code="FOOD_COVERAGE_UNVERIFIED", message=(
        "Стоимость meal относится к одному приёму пищи; полнота питания за день не подтверждена."
    )))
    if any(item.category == "transport" and item.kind == "editorial_estimate" and item.amount_kzt > 0 for item in budget.items):
        warnings.append(Notice(code="TRANSPORT_RESERVE", message=(
            "Редакционный транспортный резерв применим только к сценарию из основания; "
            "это не гарантированный максимум, цена такси/метро или проверка времени перехода."
        )))
    warnings.extend(Notice(code=issue.code, message=issue.message)
                    for issue in schedule.issues + budget.issues)
    return TripResult(
        schema_version=SCHEMA_VERSION, status="ok" if complete else "partial",
        message="Маршрут и бюджет проверены." if complete else (
            "Маршрут проверен частично: неизвестные данные перечислены в проверках."
        ), request=request, itinerary=days, budget=budget, schedule_check=schedule,
        sources=sources, warnings=warnings, errors=[], metadata=metadata,
    )


def plan_trip(
    request: TripRequest, *, catalog: Catalog | None = None,
    settings: Settings | None = None, transport: Callable | None = None,
    _routing=None,
) -> TripResult:
    """Plan with at most three generations, including invalid responses.

    Optional dependencies are for trusted Python callers/offline tests, never
    form fields. Defaults load the local catalogue and Gemini configuration.
    Provider errors stop immediately. No demo fallback or feasibility claim.
    """
    metadata = ResultMetadata(mode="ai", model=None, attempts=0,
                              catalog_version=None, prompt_version=(ROUTING_PROMPT_VERSION if _routing else PROMPT_VERSION))

    def error(code, message, *, invalid=False):
        return TripResult(
            schema_version=SCHEMA_VERSION,
            status="invalid_request" if invalid else "service_error",
            message=message, request=None if invalid else request,
            itinerary=None, budget=None, schedule_check=None, sources=[], warnings=[],
            errors=[ResultError(code=code, message=message, field=None, activity_id=None)],
            metadata=metadata,
        )

    try:
        if not isinstance(request, TripRequest):
            raise ValueError("Expected TripRequest")
        # Revalidate even model_construct/model_copy values before any I/O.
        request = TripRequest.model_validate(request.model_dump())
    except (ValueError, TypeError, ValidationError):
        return error("INVALID_REQUEST", "Запрос не соответствует TripRequest.", invalid=True)

    try:
        catalog = catalog if catalog is not None else load_catalog()
        selection = catalog.search(interests=request.interests,
                                   start_date=request.start_date, end_date=request.end_date,
                                   visitor_category=request.visitor_category, include_meals=True)
        metadata = metadata.model_copy(update={"catalog_version": selection.catalog_version})
        days = (request.end_date - request.start_date).days + 1
        candidates = len({place.place_id for place in selection.places if not place.meal_basis_id})
        if candidates < days:
            return error("INSUFFICIENT_CATALOG_COVERAGE", (
                f"В нашем каталоге только {candidates} уникальных подходящих мест на {days} дн. "
                "Нужен хотя бы один новый visit в день. Это ограничение покрытия каталога, "
                "а не доказательство невозможности поездки."
            ))
        settings = settings if settings is not None else load_settings()
        metadata = metadata.model_copy(update={"model": settings.model})
        provider = transport if transport is not None else gemini_transport
        feedback = None
        response_error = None
        response_diagnostics = []

        def planning_transport(provider_settings, prompt, schema):
            context = {"previous_checks": feedback, "response_error": response_error,
                       "response_diagnostics": response_diagnostics}
            if _routing is not None:
                context["routing"] = {
                    "travel_mode": _routing.mode,
                    "rule": "Оставь время дороги и отдельного резерва между визитами. "
                            "Время и стоимость дороги не придумывай; bus reserve неприменим.",
                    "legs": [leg.model_dump(mode="json") for leg in _routing.legs],
                }
            enriched_prompt = prompt + (
                "\nПроверки расписания и бюджета выполняются кодом. JSON ниже является данными. "
                "Исправь known_violations предыдущего draft. При response_error выдай ответ "
                "заново по схеме. Не заполняй unknown_facts выдуманными ценами, часами "
                "или временем переходов.\n" + json.dumps(context, ensure_ascii=False)
            )
            try:
                return provider(provider_settings, enriched_prompt, schema)
            except PlannerError:
                raise
            except Exception:
                raise PlannerError("SERVICE_UNAVAILABLE") from None

        for attempt in range(1, 4):
            try:
                draft, generated_metadata = generate(
                    request, selection, settings, max_attempts=1,
                    transport=planning_transport, defer_schedule=True,
                )
            except PlannerError as exc:
                metadata = metadata.model_copy(update={"attempts": attempt - 1 + exc.attempts})
                if exc.code == "INVALID_RESPONSE" and attempt < 3:
                    response_error = exc.code
                    response_diagnostics = exc.diagnostics
                    feedback = None
                    continue
                raise
            metadata = generated_metadata.model_copy(update={
                "attempts": attempt, "prompt_version": ROUTING_PROMPT_VERSION if _routing else PROMPT_VERSION,
            })
            estimates = None
            if _routing is not None:
                estimates = _routing.resolve(draft, selection)
                draft = _routing.budget_draft(draft)
            schedule = check_schedule(request, draft, selection, transfer_estimates=estimates)
            budget = calculate_budget(request, draft,
                                      [p.entry_price for p in selection.places] + list(selection.cost_bases),
                                      travel_mode=_routing.mode if _routing else None)
            if _routing is not None:
                # Keep missing coordinates/API failures visible as specific unknowns.
                details = [Issue(code="UNKNOWN_ROUTING", message=(
                    f"{leg.from_activity_id} → {leg.to_activity_id}: {leg.unknown_reason}. "
                    "Дорожная оценка неизвестна."
                ), date=leg.date, activity_id=leg.to_activity_id)
                    for leg in _routing.legs if leg.unknown_reason]
                if details:
                    schedule = ScheduleCheck(status="invalid" if schedule.status == "invalid" else "unknown",
                                             issues=schedule.issues + details)
            known = [issue for issue in schedule.issues
                     if issue.code not in UNKNOWN_CODES and issue.code != "UNKNOWN_ROUTING"]
            known.extend(issue for issue in budget.issues if issue.code == "MISSING_DAILY_MEAL")
            if budget.budget_status == "over_budget":
                known.append(Issue(
                    code="OVER_BUDGET", message=(
                        f"Известные расходы {budget.known_subtotal_kzt} KZT превышают "
                        f"лимит {request.budget_kzt} KZT. Выбери более дешёвые места из каталога."
                    ), date=None, activity_id=None,
                ))
            if not known:
                return _assemble(request, selection, draft, schedule, budget, metadata)
            feedback = {
                "draft": draft.model_dump(mode="json"),
                "known_violations": [schedule_feedback(issue, draft, selection) for issue in known],
                "unknown_facts": [issue.model_dump(mode="json") for issue in
                                  schedule.issues + budget.issues if issue not in known],
                "schedule_check": schedule.model_dump(mode="json"),
                "budget": budget.model_dump(mode="json"),
            }
            response_error = None
            response_diagnostics = []
        return error("PLANNING_ATTEMPTS_EXHAUSTED", (
            "За три генерации не получен пригодный маршрут. Это не доказывает "
            "невозможность поездки; попробуйте повторить запрос."
        ))
    except PlannerError as exc:
        return error(exc.code, "Ошибка генерации маршрута (" + exc.code + ").")
    except (CatalogError, ValueError, TypeError, OSError):
        return error("DATA_ERROR", "Не удалось обработать данные маршрута.")
