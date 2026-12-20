import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.main import app


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_company_data_and_search_are_requested_from_companies_house(self):
        requests = []

        def handler(request):
            requests.append(request)
            if request.url.path == "/search/companies":
                return httpx.Response(200, json={"items": [{"title": "TUNIC & CO UK LIMITED", "company_number": "15259143"}]})
            return httpx.Response(200, json={"company_number": "15259143", "company_name": "TUNIC & CO UK LIMITED"})

        original_client = httpx.AsyncClient

        def mock_client(*args, **kwargs):
            return original_client(*args, transport=httpx.MockTransport(handler), **kwargs)

        with patch.dict(os.environ, {"COMPANIES_HOUSE_API_KEY": "test-key"}), \
             patch("app.sources.httpx.AsyncClient", side_effect=mock_client):
            search = self.client.get("/api/search", params={"q": "Tunic"})
            profile = self.client.get("/api/company/15259143/profile")

        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["items"][0]["company_number"], "15259143")
        self.assertEqual(profile.json()["company_name"], "TUNIC & CO UK LIMITED")
        self.assertEqual(requests[0].url.params["q"], "Tunic")
        self.assertEqual(requests[1].url.path, "/company/15259143")
        self.assertTrue(requests[1].headers["authorization"].startswith("Basic "))

    def test_errors_are_explicit_and_do_not_expose_the_key(self):
        original_client = httpx.AsyncClient

        def mock_client(*args, **kwargs):
            transport = httpx.MockTransport(lambda request: httpx.Response(401))
            return original_client(*args, transport=transport, **kwargs)

        with patch.dict(os.environ, {"COMPANIES_HOUSE_API_KEY": "secret-test-key"}), \
             patch("app.sources.httpx.AsyncClient", side_effect=mock_client):
            response = self.client.get("/api/company/15259143/profile")
        self.assertEqual(response.status_code, 502)
        self.assertIn("rejected", response.json()["detail"])
        self.assertNotIn("secret-test-key", response.text)

        with patch.dict(os.environ, {}, clear=True):
            response = self.client.get("/api/company/15259143/profile")
        self.assertEqual(response.status_code, 503)
        self.assertIn("not configured", response.json()["detail"])

    def test_mock_never_claims_to_have_performed_a_real_search(self):
        response = self.client.get("/api/company/15259143/adverse-media")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["simulated"])
        self.assertTrue(data["fixture_available"])
        self.assertEqual(data["results"], [])
        self.assertIn("no real news", data["notice"])

        forestry = self.client.get("/api/company/06455149/adverse-media").json()
        self.assertTrue(forestry["simulated"])
        self.assertTrue(forestry["fixture_available"])
        self.assertEqual(len(forestry["results"]), 1)
        self.assertEqual(forestry["results"][0]["url"], "https://www.bbc.co.uk/news/articles/crm932z8vx1o")
        self.assertIn("company identity", forestry["results"][0]["excerpt"])

        unknown = self.client.get("/api/company/12345678/adverse-media").json()
        self.assertFalse(unknown["fixture_available"])
        self.assertIn("not evidence", unknown["notice"])

    def test_upstream_timeout_is_reported(self):
        original_client = httpx.AsyncClient

        def handler(request):
            raise httpx.ReadTimeout("upstream timeout", request=request)

        def mock_client(*args, **kwargs):
            return original_client(*args, transport=httpx.MockTransport(handler), **kwargs)

        with patch.dict(os.environ, {"COMPANIES_HOUSE_API_KEY": "test-key"}), \
             patch("app.sources.httpx.AsyncClient", side_effect=mock_client):
            response = self.client.get("/api/company/15259143/officers")
        self.assertEqual(response.status_code, 504)
        self.assertIn("timed out", response.json()["detail"])

    def test_invalid_queries_are_rejected(self):
        self.assertEqual(self.client.get("/api/search", params={"q": "  "}).status_code, 422)
        self.assertEqual(self.client.get("/api/company/12-34/profile").status_code, 422)
        self.assertEqual(self.client.get("/api/company/12345678/unknown").status_code, 422)


if __name__ == "__main__":
    unittest.main()
