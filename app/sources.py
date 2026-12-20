import os
import asyncio
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx


BASE_URL = "https://api.company-information.service.gov.uk"
GOV_UK_SEARCH_URL = "https://www.gov.uk/api/search.json"
TIMEOUT_SECONDS = 8.0


class SourceError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


async def companies_house_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    key = os.environ.get("COMPANIES_HOUSE_API_KEY")
    if not key:
        raise SourceError("Companies House API key is not configured.", 503)

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(
                f"{BASE_URL}{path}", params=params, auth=(key, "")
            )
    except httpx.TimeoutException as exc:
        raise SourceError("Companies House request timed out.", 504) from exc
    except httpx.RequestError as exc:
        raise SourceError("Could not reach Companies House.") from exc

    if response.status_code == 404:
        raise SourceError("No matching Companies House record was found.", 404)
    if response.status_code in (401, 403):
        raise SourceError("Companies House rejected the configured API key.", 502)
    if response.status_code == 429:
        raise SourceError("Companies House rate limit reached; try again later.", 503)
    if not response.is_success:
        raise SourceError(f"Companies House returned HTTP {response.status_code}.")
    try:
        data = response.json()
    except ValueError as exc:
        raise SourceError("Companies House returned invalid JSON.") from exc
    if not isinstance(data, dict):
        raise SourceError("Companies House returned an unexpected response.")
    return data


async def search_companies(query: str) -> dict[str, Any]:
    return await companies_house_get(
        "/search/companies", {"q": query, "items_per_page": 10}
    )


async def search_sfo_cases(company_name: str) -> dict[str, Any]:
    name = re.sub(r"\s+(?:limited|ltd|plc|llp)\.?$", "", company_name, flags=re.IGNORECASE).strip()
    name = (name or company_name).replace('"', " ").strip()
    if not any(char.isalnum() for char in name):
        raise SourceError("SFO case search not run: registered company name is invalid.")
    query = f'"{name}"'
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(GOV_UK_SEARCH_URL, params={
                "q": query,
                "filter_organisations": "serious-fraud-office",
                "filter_format": "sfo_case",
                "count": 10,
                "fields": "title,link,description,public_timestamp",
            })
    except httpx.TimeoutException as exc:
        raise SourceError("GOV.UK SFO case search timed out.", 504) from exc
    except httpx.RequestError as exc:
        raise SourceError("Could not reach GOV.UK SFO case search.") from exc
    if not response.is_success:
        raise SourceError(f"GOV.UK SFO case search returned HTTP {response.status_code}.")
    try:
        data = response.json()
    except ValueError as exc:
        raise SourceError("GOV.UK SFO case search returned invalid JSON.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise SourceError("GOV.UK SFO case search returned an invalid result list.")
    total = data.get("total")
    if type(total) is not int or total < 0:
        raise SourceError("GOV.UK SFO case search returned an invalid result count.")
    results = []
    for item in data["results"]:
        if not isinstance(item, dict):
            raise SourceError("GOV.UK SFO case search returned an invalid result.")
        path = item.get("link")
        title = item.get("title")
        if (not isinstance(path, str) or not re.fullmatch(r"/sfo-cases/[a-zA-Z0-9_-]+/?", path)
                or not isinstance(title, str) or not title.strip()):
            raise SourceError("GOV.UK SFO case search returned an invalid case link or title.")
        description = item.get("description")
        published = item.get("public_timestamp")
        if not all(value is None or isinstance(value, str) for value in (description, published)):
            raise SourceError("GOV.UK SFO case search returned invalid case details.")
        results.append({
            "title": title, "description": description, "public_timestamp": published,
            "url": f"https://www.gov.uk{path}",
        })
    if len(results) > 10 or total < len(results):
        raise SourceError("GOV.UK SFO case search returned inconsistent result counts.")
    return {"query": query, "results": results, "total": total}


async def company_section(company_number: str, section: str) -> dict[str, Any]:
    path = f"/company/{quote(company_number, safe='')}"
    if section != "profile":
        path += f"/{section}"
    params = {"items_per_page": 10} if section != "profile" else None
    return await companies_house_get(path, params)


async def officer_appointments(path: str) -> int:
    if not re.fullmatch(r"/officers/[A-Za-z0-9_-]+/appointments", path):
        raise SourceError("The officer's appointments link is missing or invalid.")
    data = await companies_house_get(path, {"filter": "active", "items_per_page": 1})
    total = data.get("total_results")
    if type(total) is not int or total < 0:
        raise SourceError("The active appointment count was not provided.")
    return total


async def enriched_officers(company_number: str) -> dict[str, Any]:
    data = await company_section(company_number, "officers")
    items = data.get("items")
    if not isinstance(items, list):
        raise SourceError("Companies House returned an invalid officers list.")
    semaphore = asyncio.Semaphore(3)

    async def enrich(item: dict[str, Any]) -> dict[str, Any]:
        officer = {
            "name": item.get("name"),
            "role": item.get("officer_role"),
            "appointed_on": item.get("appointed_on"),
            "resigned_on": item.get("resigned_on"),
            "active_appointments": None,
            "appointments_status": "unavailable",
        }
        links = item.get("links")
        officer_links = links.get("officer") if isinstance(links, dict) else None
        path = officer_links.get("appointments") if isinstance(officer_links, dict) else None
        if not isinstance(path, str):
            officer["appointments_status"] = "Appointments link not provided."
            return officer

        async def fetch_count() -> int:
            async with semaphore:
                return await officer_appointments(path)

        try:
            officer["active_appointments"] = await asyncio.wait_for(fetch_count(), timeout=3.0)
            officer["appointments_status"] = "ok"
        except SourceError as exc:
            officer["appointments_status"] = str(exc)
        except TimeoutError:
            officer["appointments_status"] = "Appointment lookup timed out."
        return officer

    if not all(isinstance(item, dict) for item in items):
        raise SourceError("Companies House returned an invalid officer entry.")
    officers = await asyncio.gather(*(enrich(item) for item in items[:10]))
    total = data.get("total_results")
    complete = type(total) is int and total <= len(officers)
    return {"items": officers, "total_results": total, "complete": complete}


def mock_adverse_media(company_number: str) -> dict[str, Any]:
    fixtures = {
        "15259143": [],
        "06455149": [{
            "title": "BBC: Men jailed over tree-planting investment scam",
            "url": "https://www.bbc.co.uk/news/articles/crm932z8vx1o",
            "excerpt": (
                "The BBC reports that three former directors of Ethical Forestry Ltd "
                "were jailed after admitting fraudulent trading in a tree-planting "
                "investment scheme. Check the article and company identity."
            ),
            "fixture_type": "article_summary",
            "review_as_potential_risk": True,
        }],
    }
    return {
        "source": "Mock adverse-media register",
        "simulated": True,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "fixture_available": company_number in fixtures,
        "results": fixtures.get(company_number, []),
        "notice": (
            "Manually configured fixture only; no real news or media search was performed. "
            "An empty fixture is not evidence that adverse coverage does not exist."
        ),
    }
