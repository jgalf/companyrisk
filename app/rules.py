import calendar
from datetime import date
from typing import Any

from app.models import Completeness, Indicator


RULES_VERSION = "1.0"


def add_months(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 + months
    year, month = divmod(month_index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def assess(profile: dict[str, Any], today: date) -> list[Indicator]:
    status = profile.get("company_status")
    if status == "dissolved":
        status_rating = "red"
        status_message = "Companies House reports that the company is dissolved."
    else:
        status_rating = "unknown"
        status_message = "No demonstration rule is defined for this status."

    incorporation = profile.get("date_of_creation")
    try:
        created = date.fromisoformat(incorporation) if isinstance(incorporation, str) else None
    except ValueError:
        created = None
    if created is None or created > today:
        age_rating = "unknown"
        age_message = "A valid incorporation date is unavailable."
    elif today < add_months(created, 1):
        age_rating = "red"
        age_message = "Less than one calendar month old under the demonstration rule."
    elif today < add_months(created, 10):
        age_rating = "amber"
        age_message = "At least one but less than ten calendar months old under the demonstration rule."
    else:
        age_rating = "unknown"
        age_message = "No demonstration rule is defined for companies at least ten months old."

    return [
        Indicator(id="status", title="Company status", rating=status_rating,
                  explanation=status_message, evidence_ids=["profile"] if status else [],
                  rule_version=RULES_VERSION),
        Indicator(id="age", title="Company age", rating=age_rating,
                  explanation=age_message, evidence_ids=["profile"] if created else [],
                  rule_version=RULES_VERSION),
    ]


def completeness(profile: dict[str, Any]) -> Completeness:
    fields = ("company_name", "company_number", "company_status",
              "date_of_creation", "registered_office_address")
    def present(value: Any) -> bool:
        if isinstance(value, dict):
            return any(present(item) for item in value.values())
        return value is not None and value != ""

    filled = sum(present(profile.get(field)) for field in fields)
    return Completeness(
        filled=filled, total=len(fields), percentage=round(100 * filled / len(fields), 1),
        definition="Populated Companies House identity fields: name, number, status, incorporation date and address. Not a risk or quality score.",
    )
