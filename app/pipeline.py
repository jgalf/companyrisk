import asyncio
import json
import time
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from app import llm
from app.models import Evidence, Report, SourceResult, StructuredReport
from app.rules import RULES_VERSION, assess, completeness
from app.sources import SourceError, company_section, enriched_officers, mock_adverse_media, search_sfo_cases


SOURCE_BUDGET = 5.0
MODEL_BUDGET = llm.REQUEST_TIMEOUT
MODEL_PROGRESS_INTERVAL = 4.0
SOURCE_IDS = ("profile", "officers", "filing-history", "adverse-media", "sfo-cases")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def source_result(source_id: str, status: str, message: str, number: str,
                  data: dict[str, Any] | None = None) -> SourceResult:
    if source_id == "sfo-cases":
        url = "https://www.gov.uk/sfo-cases"
    elif source_id == "adverse-media":
        url = None
    else:
        url = f"https://find-and-update.company-information.service.gov.uk/company/{number}"
    if url and source_id in ("officers", "filing-history"):
        url += f"/{source_id}"
    return SourceResult(id=source_id, status=status, message=message, retrieved_at=now(),
                        url=url, data=data or {})


def profile_data(raw: dict[str, Any], number: str) -> dict[str, Any]:
    if raw.get("company_number") != number:
        raise SourceError("Companies House did not return the requested company identity.")
    keys = ("company_name", "company_number", "company_status", "date_of_creation",
            "has_insolvency_history", "has_been_liquidated")
    data = {key: raw[key] for key in keys if key in raw}
    nested_fields = {
        "registered_office_address": ("address_line_1", "address_line_2", "locality",
                                      "region", "postal_code", "country"),
        "accounts": ("overdue", "next_due"),
        "confirmation_statement": ("overdue", "next_due", "last_made_up_to"),
    }
    for key, fields in nested_fields.items():
        value = raw.get(key)
        if isinstance(value, dict):
            data[key] = {field: value[field] for field in fields if field in value}
    return data


async def get_source(source_id: str, number: str) -> SourceResult:
    try:
        if source_id == "adverse-media":
            data = mock_adverse_media(number)
            return source_result(source_id, "simulated", data["notice"], number, data)
        if source_id == "officers":
            data = await enriched_officers(number)
            complete = data["complete"] and all(
                item["appointments_status"] == "ok" for item in data["items"]
            )
            status = "ok" if complete else "partial"
            message = ("Officer list and appointment counts retrieved." if complete else
                       "Officer list or appointment counts are incomplete.")
            return source_result(source_id, status, message, number, data)
        raw = await company_section(number, source_id)
        if source_id == "profile":
            return source_result(source_id, "ok", "Company profile retrieved.", number,
                                 profile_data(raw, number))
        items = raw.get("items")
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise SourceError("Companies House returned an invalid filing history.")
        filings = [{key: item[key] for key in ("date", "description", "category", "type", "transaction_id")
                    if key in item} for item in items[:10]]
        total = raw.get("total_count")
        complete = type(total) is int and total <= len(filings)
        data = {"items": filings, "total_count": total, "complete": complete}
        return source_result(source_id, "ok" if complete else "partial",
                             "Filing history retrieved." if complete else
                             "Only part of the filing history was retrieved.", number, data)
    except SourceError as exc:
        return source_result(source_id, "error", str(exc), number)


async def get_sfo_source(number: str, profile_task: asyncio.Task[SourceResult]) -> SourceResult:
    profile = await asyncio.shield(profile_task)
    name = profile.data.get("company_name")
    if profile.status != "ok" or not isinstance(name, str) or not name.strip():
        return source_result("sfo-cases", "error",
                             "SFO case search not run: registered company name unavailable.", number)
    try:
        data = await search_sfo_cases(name.strip())
    except SourceError as exc:
        return source_result("sfo-cases", "error", str(exc), number)
    message = ("Search results are unverified leads and may concern unrelated entities. "
               "No results do not prove that no case exists.")
    if data["total"] > len(data["results"]):
        message = "Not all results are shown. " + message
    return source_result("sfo-cases", "partial" if data["total"] > len(data["results"]) else "ok",
                         message, number, data)


def build_evidence(sources: list[SourceResult]) -> list[Evidence]:
    evidence = []
    for source in sources:
        if source.id == "profile" and source.data:
            evidence.append(Evidence(id="profile", source_id=source.id, url=source.url, data=source.data))
        elif source.id in ("officers", "filing-history", "adverse-media", "sfo-cases"):
            items = source.data.get("results" if source.id in ("adverse-media", "sfo-cases") else "items", [])
            for index, item in enumerate(items):
                evidence.append(Evidence(id=f"{source.id}-{index}", source_id=source.id,
                                         url=item.get("url") if source.id in ("adverse-media", "sfo-cases") else source.url,
                                         data=item))
    return evidence


def event(name: str, data: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


async def report_events(number: str) -> AsyncIterator[str]:
    started = time.monotonic()
    profile_task = asyncio.create_task(get_source("profile", number))
    tasks = {profile_task: "profile"}
    tasks.update({asyncio.create_task(get_source(source_id, number)): source_id
                  for source_id in SOURCE_IDS if source_id not in ("profile", "sfo-cases")})
    tasks[asyncio.create_task(get_sfo_source(number, profile_task))] = "sfo-cases"
    results: dict[str, SourceResult] = {}
    try:
        pending = set(tasks)
        deadline = started + SOURCE_BUDGET
        while pending:
            done, pending = await asyncio.wait(
                pending, timeout=max(0, deadline - time.monotonic()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                break
            for task in done:
                result = task.result()
                results[result.id] = result
                yield event("source", result.model_dump(mode="json"))
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
            for task in pending:
                source_id = tasks[task]
                result = source_result(source_id, "timeout", "Source deadline exceeded.", number)
                results[source_id] = result
                yield event("source", result.model_dump(mode="json"))

        sources = [results[source_id] for source_id in SOURCE_IDS]
        evidence = build_evidence(sources)
        profile = results["profile"].data
        assessed_at = datetime.now(timezone.utc)
        indicators = assess(profile, assessed_at.date())

        def make_report(model_status: str, structured: StructuredReport | None = None) -> Report:
            return Report(
                schema_version="3.0", status="partial", company_number=number,
                generated_at=now(), assessment_date=assessed_at.date().isoformat(),
                sources=sources, evidence=evidence, structured=structured,
                model_status=model_status, indicators=indicators,
                completeness=completeness(profile), prompt_version=llm.PROMPT_VERSION,
                model=llm.MODEL, rules_version=RULES_VERSION,
                duration_ms=round((time.monotonic() - started) * 1000),
            )

        structured = None
        model_status = "Not run: company identity could not be verified."
        if profile:
            yield event("model", {"status": "processing", "message": "Claude is synthesizing the evidence and demonstration indicators."})
            yield event("partial_report", make_report("Claude is processing.").model_dump(mode="json"))
            notes: list[dict[str, Any]] = []
            for source in sources:
                note: dict[str, Any] = {
                    "id": source.id, "status": source.status, "message": source.message,
                }
                if source.id == "sfo-cases" and "results" in source.data:
                    note["returned_results"] = len(source.data["results"])
                    note["total_results"] = source.data["total"]
                notes.append(note)
            model_started = time.monotonic()
            model_task = asyncio.create_task(llm.structure_report(evidence, notes, indicators))
            try:
                done, _ = await asyncio.wait({model_task}, timeout=min(MODEL_PROGRESS_INTERVAL, MODEL_BUDGET))
                if not done:
                    yield event("model", {"status": "processing",
                                          "message": "Claude is still processing; source results are available below."})
                remaining = max(0, MODEL_BUDGET - (time.monotonic() - model_started))
                structured = await asyncio.wait_for(model_task, remaining)
                model_status = "ok"
            except TimeoutError:
                model_status = "Claude request timed out."
            except llm.ModelError as exc:
                model_status = str(exc)
            finally:
                if not model_task.done():
                    model_task.cancel()
                await asyncio.gather(model_task, return_exceptions=True)

        report = make_report(model_status, structured)
        yield event("report", report.model_dump(mode="json"))
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
