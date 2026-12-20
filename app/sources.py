import os
import asyncio
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx


BASE_URL = "https://api.company-information.service.gov.uk"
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
    }
    return {
        "source": "Mock adverse-media register",
        "simulated": True,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "fixture_available": company_number in fixtures,
        "results": fixtures.get(company_number, []),
        "notice": (
            "Synthetic fixture only; no real news or media search was performed. "
            "An empty fixture is not evidence that adverse coverage does not exist."
        ),
    }
