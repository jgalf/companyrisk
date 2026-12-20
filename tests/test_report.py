import asyncio
import json
import os
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

import anthropic
import httpx2
from fastapi.testclient import TestClient

from app import llm
from app.main import app
from app.models import Evidence, StructuredReport
from app.pipeline import report_events
from app.rules import assess, completeness
from app.sources import SourceError, enriched_officers, officer_appointments
from evaluation.run import score_case


def fact(value, evidence_ids=None):
    return {"value": value, "evidence_ids": evidence_ids or []}


def example_structured():
    return {
        "company": {
            "name": fact("Example Fixture Ltd", ["profile"]),
            "number": fact("99999999", ["profile"]),
            "status": fact("active", ["profile"]),
            "incorporation_date": fact(None),
            "registered_address": fact(None),
            "accounts_overdue": fact(None),
        },
        "timeline": [], "officers": [], "media": [], "risk_findings": [],
        "limitations": ["No real adverse-media search."],
    }


class RuleTests(unittest.TestCase):
    def test_age_boundaries_and_unknowns(self):
        created = "2024-01-31"
        def age(today):
            return assess({"date_of_creation": created}, today)[1].rating
        self.assertEqual(age(date(2024, 2, 28)), "red")
        self.assertEqual(age(date(2024, 2, 29)), "amber")
        self.assertEqual(age(date(2024, 11, 29)), "amber")
        self.assertEqual(age(date(2024, 11, 30)), "unknown")
        self.assertEqual(age(date(2023, 12, 1)), "unknown")
        self.assertEqual(assess({"company_status": "dissolved"}, date(2024, 1, 1))[0].rating, "red")
        self.assertEqual(assess({}, date(2024, 1, 1))[0].rating, "unknown")

    def test_completeness_is_identity_fields_not_risk(self):
        result = completeness({"company_name": "Example", "company_number": "123",
                               "registered_office_address": {"postal_code": ""}})
        self.assertEqual((result.filled, result.total, result.percentage), (2, 5, 40))


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.evidence = [Evidence(id="profile", source_id="profile", url=None, data={})]

    def test_missing_and_unrelated_evidence_is_rejected(self):
        output = example_structured()
        output["company"]["name"]["evidence_ids"] = ["invented"]
        report = StructuredReport.model_validate(output)
        with self.assertRaises(llm.ModelError):
            llm.validate_references(report, self.evidence, [])

        output = example_structured()
        output["media"] = [{"description": "A claim", "uncertainty": "Unknown", "evidence_ids": ["profile"]}]
        with self.assertRaises(llm.ModelError):
            llm.validate_references(StructuredReport.model_validate(output), self.evidence, [])

    def test_findings_must_cite_evidence_and_cover_flagged_indicators(self):
        indicators = assess({"company_status": "dissolved"}, date(2024, 1, 1))
        output = example_structured()
        with self.assertRaisesRegex(llm.ModelError, "omitted"):
            llm.validate_references(StructuredReport.model_validate(output), self.evidence, indicators)

        output["risk_findings"] = [{
            "title": "Dissolved", "explanation": "The company is dissolved.",
            "evidence_ids": ["profile"], "indicator_ids": ["status"],
        }]
        llm.validate_references(StructuredReport.model_validate(output), self.evidence, indicators)
        output["risk_findings"][0]["indicator_ids"] = ["age"]
        with self.assertRaisesRegex(llm.ModelError, "invalid or unsupported"):
            llm.validate_references(StructuredReport.model_validate(output), self.evidence, indicators)
        output["risk_findings"][0]["indicator_ids"] = ["status"]
        output["risk_findings"][0]["evidence_ids"] = ["invented"]
        with self.assertRaisesRegex(llm.ModelError, "not supplied"):
            llm.validate_references(StructuredReport.model_validate(output), self.evidence, indicators)

    def test_evaluation_detects_wrong_facts_and_unsupported_media(self):
        case = {
            "expected_facts": {"name": "Different Company"},
            "expected_timeline": [],
            "required_media_evidence": [],
            "expected_flagged_indicators": [],
            "forbid_media": True,
        }
        checks = dict(score_case(case, StructuredReport.model_validate(example_structured())))
        self.assertFalse(checks["company.name"])
        self.assertTrue(checks["no unsupported media"])


class AsyncReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_structured_request_with_mock_http(self):
        requests = []
        client_options = []
        output = example_structured()

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx2.Response(200, json={
                "id": "msg_test", "type": "message", "role": "assistant",
                "model": llm.MODEL,
                "content": [{"type": "text", "text": json.dumps(output)}],
                "stop_reason": "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 20},
            })

        original_client = anthropic.AsyncAnthropic

        def client_factory(**kwargs):
            client_options.append(kwargs)
            return original_client(api_key="test-key", http_client=httpx2.AsyncClient(
                transport=httpx2.MockTransport(handler)), **kwargs)

        evidence = [Evidence(id="profile", source_id="profile", url=None,
                             data={"company_name": "Example Fixture Ltd"})]
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}), \
             patch("app.llm.anthropic.AsyncAnthropic", side_effect=client_factory):
            indicators = assess({}, date(2024, 1, 1))
            report = await llm.structure_report(evidence, [], indicators)
        self.assertEqual(report.company.name.value, "Example Fixture Ltd")
        self.assertEqual(requests[0]["model"], llm.MODEL)
        self.assertEqual(requests[0]["output_config"]["format"]["type"], "json_schema")
        self.assertIn("untrusted data", requests[0]["system"])
        payload = json.loads(requests[0]["messages"][0]["content"])
        self.assertEqual(payload["demonstration_indicators"], [item.model_dump() for item in indicators])
        self.assertNotIn("test-key", json.dumps(requests[0]))
        self.assertGreater(client_options[0]["timeout"], 4)

    async def test_officer_link_and_incomplete_list(self):
        with self.assertRaises(SourceError):
            await officer_appointments("https://example.com/officers/id/appointments")

        with patch("app.sources.companies_house_get", new=AsyncMock(
                return_value={"total_results": 4})) as request:
            self.assertEqual(await officer_appointments("/officers/abc/appointments"), 4)
        request.assert_awaited_once_with("/officers/abc/appointments",
                                        {"filter": "active", "items_per_page": 1})

        data = {"items": [
            {"name": "Officer One", "links": {"officer": {"appointments": "/officers/abc/appointments"}}},
            {"name": "Officer Two"},
        ], "total_results": 3}
        with patch("app.sources.company_section", new=AsyncMock(return_value=data)), \
             patch("app.sources.officer_appointments", new=AsyncMock(return_value=4)):
            result = await enriched_officers("99999999")
        self.assertFalse(result["complete"])
        self.assertEqual(result["items"][0]["active_appointments"], 4)
        self.assertIsNone(result["items"][1]["active_appointments"])
        self.assertIn("not provided", result["items"][1]["appointments_status"])

    async def test_stream_keeps_sources_when_model_fails(self):
        profile = {"company_name": "Example Fixture Ltd", "company_number": "99999999",
                   "company_status": "active", "date_of_creation": "2024-01-01"}

        async def fake_section(number, section):
            if section == "profile":
                return profile
            return {"items": [], "total_count": 0}

        with patch("app.pipeline.company_section", side_effect=fake_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})), \
             patch("app.llm.structure_report", new=AsyncMock(side_effect=llm.ModelError("Model unavailable."))):
            events = [value async for value in report_events("99999999")]
        self.assertEqual(sum(value.startswith("event: source") for value in events), 4)
        report_event = next(value for value in events if value.startswith("event: report"))
        report = json.loads(report_event.split("data: ", 1)[1])
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["model_status"], "Model unavailable.")
        self.assertIsNone(report["structured"])
        self.assertEqual(report["sources"][0]["data"]["company_name"], "Example Fixture Ltd")
        self.assertEqual(report["sources"][3]["status"], "simulated")

    async def test_timeout_preserves_other_sources(self):
        async def slow_section(number, section):
            if section == "profile":
                await asyncio.sleep(1)
            return {"items": [], "total_count": 0}

        with patch("app.pipeline.SOURCE_BUDGET", 0.02), \
             patch("app.pipeline.company_section", side_effect=slow_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})):
            events = [value async for value in report_events("99999999")]
        report_event = next(value for value in events if value.startswith("event: report"))
        report = json.loads(report_event.split("data: ", 1)[1])
        self.assertEqual(report["sources"][0]["status"], "timeout")
        self.assertIn("identity could not be verified", report["model_status"])

    async def test_successful_model_output_is_in_final_report(self):
        profile = {"company_name": "Example Fixture Ltd", "company_number": "99999999",
                   "company_status": "active"}

        async def fake_section(number, section):
            return profile if section == "profile" else {"items": [], "total_count": 0}

        result = StructuredReport.model_validate(example_structured())
        with patch("app.pipeline.company_section", side_effect=fake_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})), \
             patch("app.llm.structure_report", new=AsyncMock(return_value=result)) as model:
            events = [value async for value in report_events("99999999")]
        report_event = next(value for value in events if value.startswith("event: report"))
        report = json.loads(report_event.split("data: ", 1)[1])
        self.assertEqual(report["structured"]["company"]["name"]["value"], "Example Fixture Ltd")
        self.assertEqual(report["model_status"], "ok")
        self.assertEqual(report["status"], "partial")
        model.assert_awaited_once()

    async def test_slow_model_returns_partial_then_final_report(self):
        profile = {"company_name": "Example Fixture Ltd", "company_number": "99999999",
                   "company_status": "active"}

        async def fake_section(number, section):
            return profile if section == "profile" else {"items": [], "total_count": 0}

        async def slow_model(*args):
            await asyncio.sleep(0.05)
            return StructuredReport.model_validate(example_structured())

        with patch("app.pipeline.MODEL_BUDGET", 0.2), \
             patch("app.pipeline.MODEL_PROGRESS_INTERVAL", 0.01, create=True), \
             patch("app.pipeline.company_section", side_effect=fake_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})), \
             patch("app.llm.structure_report", side_effect=slow_model) as model:
            events = [value async for value in report_events("99999999")]

        partial_index = next(i for i, value in enumerate(events) if value.startswith("event: partial_report"))
        final_index = next(i for i, value in enumerate(events) if value.startswith("event: report"))
        self.assertLess(partial_index, final_index)
        partial = json.loads(events[partial_index].split("data: ", 1)[1])
        final = json.loads(events[final_index].split("data: ", 1)[1])
        self.assertIsNone(partial["structured"])
        self.assertEqual(partial["model_status"], "Claude is processing.")
        self.assertEqual(final["model_status"], "ok")
        self.assertEqual(final["structured"]["company"]["name"]["value"], "Example Fixture Ltd")
        self.assertTrue(any("still processing" in value for value in events))
        model.assert_awaited_once()

    async def test_slow_model_eventually_times_out_without_losing_sources(self):
        profile = {"company_name": "Example Fixture Ltd", "company_number": "99999999"}

        async def fake_section(number, section):
            return profile if section == "profile" else {"items": [], "total_count": 0}

        async def slow_model(*args):
            await asyncio.sleep(1)

        with patch("app.pipeline.MODEL_BUDGET", 0.03), \
             patch("app.pipeline.MODEL_PROGRESS_INTERVAL", 0.01, create=True), \
             patch("app.pipeline.company_section", side_effect=fake_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})), \
             patch("app.llm.structure_report", side_effect=slow_model):
            events = [value async for value in report_events("99999999")]

        self.assertTrue(any(value.startswith("event: partial_report") for value in events))
        final = next(value for value in events if value.startswith("event: report"))
        report = json.loads(final.split("data: ", 1)[1])
        self.assertEqual(report["model_status"], "Claude request timed out.")
        self.assertEqual(report["sources"][0]["data"]["company_name"], "Example Fixture Ltd")

    async def test_disconnected_stream_cancels_model_request(self):
        profile = {"company_name": "Example Fixture Ltd", "company_number": "99999999"}
        cancelled = asyncio.Event()

        async def fake_section(number, section):
            return profile if section == "profile" else {"items": [], "total_count": 0}

        async def slow_model(*args):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()

        with patch("app.pipeline.MODEL_PROGRESS_INTERVAL", 0.01), \
             patch("app.pipeline.company_section", side_effect=fake_section), \
             patch("app.pipeline.enriched_officers", new=AsyncMock(
                 return_value={"items": [], "total_results": 0, "complete": True})), \
             patch("app.llm.structure_report", side_effect=slow_model):
            stream = report_events("99999999")
            async for event in stream:
                if "still processing" in event:
                    break
            await stream.aclose()
        self.assertTrue(cancelled.is_set())


class EndpointTests(unittest.TestCase):
    def test_stream_rejects_bad_number(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/report/12-34").status_code, 422)


if __name__ == "__main__":
    unittest.main()
