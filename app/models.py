from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceResult(StrictModel):
    id: str
    status: Literal["ok", "partial", "error", "timeout", "simulated"]
    message: str
    retrieved_at: str
    url: str | None
    data: dict[str, Any]


class Evidence(StrictModel):
    id: str
    source_id: str
    url: str | None
    data: dict[str, Any]


class Fact(StrictModel):
    value: str | None
    evidence_ids: list[str]

    @model_validator(mode="after")
    def require_evidence(self):
        if self.value is not None and not self.evidence_ids:
            raise ValueError("A populated fact must cite evidence.")
        return self


class CompanyFacts(StrictModel):
    name: Fact
    number: Fact
    status: Fact
    incorporation_date: Fact
    registered_address: Fact
    accounts_overdue: Fact


class TimelineItem(StrictModel):
    date: str | None
    date_type: Literal["filing_date", "incorporation_date", "appointment_date", "other", "unknown"]
    description: str
    evidence_ids: list[str] = Field(min_length=1)


class OfficerItem(StrictModel):
    name: str
    role: str | None
    evidence_ids: list[str] = Field(min_length=1)


class MediaItem(StrictModel):
    description: str
    uncertainty: str
    evidence_ids: list[str] = Field(min_length=1)


class RiskFinding(StrictModel):
    title: str
    explanation: str
    evidence_ids: list[str] = Field(min_length=1)
    indicator_ids: list[str]


class SfoFinding(StrictModel):
    evidence_id: str
    relevance: Literal["possible_match", "unclear", "unlikely_match"]
    explanation: str = Field(min_length=1)


class StructuredReport(StrictModel):
    company: CompanyFacts
    timeline: list[TimelineItem]
    officers: list[OfficerItem]
    media: list[MediaItem]
    risk_findings: list[RiskFinding]
    sfo_findings: list[SfoFinding]
    limitations: list[str]


class Indicator(StrictModel):
    id: str
    title: str
    rating: Literal["red", "amber", "unknown"]
    explanation: str
    evidence_ids: list[str]
    rule_version: str


class Completeness(StrictModel):
    filled: int
    total: int
    percentage: float
    definition: str


class Report(StrictModel):
    schema_version: str
    status: Literal["complete", "partial"]
    company_number: str
    generated_at: str
    assessment_date: str
    sources: list[SourceResult]
    evidence: list[Evidence]
    structured: StructuredReport | None
    model_status: str
    indicators: list[Indicator]
    completeness: Completeness
    prompt_version: str
    model: str
    rules_version: str
    duration_ms: int
