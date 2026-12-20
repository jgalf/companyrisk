import asyncio
import json
from pathlib import Path
from datetime import date
from typing import Any

from app.llm import MODEL, PROMPT_VERSION, ModelError, structure_report
from app.models import Evidence, StructuredReport
from app.rules import assess


def score_case(case: dict[str, Any], report: StructuredReport) -> list[tuple[str, bool]]:
    checks = [
        (f"company.{name}", getattr(report.company, name).value == expected)
        for name, expected in case["expected_facts"].items()
    ]
    media_refs = {ref for item in report.media for ref in item.evidence_ids}
    checks.extend(
        (f"timeline date and type for {expected['evidence_id']}",
         any(expected["evidence_id"] in item.evidence_ids and
             item.date == expected["date"] and item.date_type == expected["date_type"]
             for item in report.timeline))
        for expected in case["expected_timeline"]
    )
    checks.extend((f"media cites {ref}", ref in media_refs)
                  for ref in case["required_media_evidence"])
    if case["forbid_media"]:
        checks.append(("no unsupported media", not report.media))
    elif case["required_media_evidence"]:
        checks.append(("media uncertainty included",
                       all(item.uncertainty.strip() for item in report.media)))
    for indicator_id in case["expected_flagged_indicators"]:
        checks.append((f"risk findings cite indicator {indicator_id}",
                       any(indicator_id in item.indicator_ids for item in report.risk_findings)))
    for expected in case.get("expected_sfo", []):
        lead = next((item for item in report.sfo_findings
                     if item.evidence_id == expected["evidence_id"]), None)
        checks.append((f"SFO relevance for {expected['evidence_id']}",
                       lead is not None and lead.relevance in expected["allowed_relevance"]))
        if expected.get("explanation_terms"):
            checks.append((f"SFO context for {expected['evidence_id']}",
                           lead is not None and any(term in lead.explanation.lower()
                                                    for term in expected["explanation_terms"])))
    return checks


async def main() -> int:
    data = json.loads((Path(__file__).parent / "cases.json").read_text())
    print(f"Fixture version: {data['version']}; prompt: {PROMPT_VERSION}; model: {MODEL}")
    passed = total = errors = 0
    for case in data["cases"]:
        try:
            evidence = [Evidence.model_validate(item) for item in case["evidence"]]
            profile = next((item.data for item in evidence if item.source_id == "profile"), {})
            indicators = assess(profile, date(2024, 6, 1))
            report = await asyncio.wait_for(
                structure_report(evidence, case["source_notes"], indicators), 60
            )
        except (ModelError, TimeoutError) as exc:
            print(f"{case['id']}: ERROR ({exc})")
            errors += 1
            continue
        checks = score_case(case, report)
        for name, ok in checks:
            print(f"{case['id']}: {'PASS' if ok else 'FAIL'} {name}")
        passed += sum(ok for _, ok in checks)
        total += len(checks)
    print(f"Passed {passed}/{total} completed checks; {errors} case(s) errored.")
    print("These checks are a small fixture evaluation, not a guarantee of factual accuracy.")
    return 0 if not errors and passed == total else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
