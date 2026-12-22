# Company risk prototype: working plan

This is the shared handoff for a take-home assignment. The brief asks for a
company research prototype with multiple sources, LLM-structured JSON, a
minimal UI, progressive results, reproducibility, and a simple quality or
completeness measure. It permits mocked sources and recommends spending no
more than 3-4 hours. See [README.md](README.md) for running instructions.

## Agreed scope and product decisions

- Start with UK companies, live Companies House data, GOV.UK SFO case search,
  and a clearly labelled simulated adverse-media source. FCA and Gazette are
  possible extensions.
- Show evidence and potential indicators, not an automated payment decision.
  The system cannot verify that a recipient's bank account belongs to the
  company, or establish that a payment is safe.
- Do not attribute fictional allegations to real companies. The Tunic & Co UK
  Limited mock-media fixture is empty; Ethical Forestry Ltd has a manually
  configured BBC article summary and link. Neither is a live media search,
  and an empty fixture is not evidence that adverse coverage does not exist.
- For objective facts, use versioned deterministic RAG rules rather than
  allowing the LLM to choose ratings. Missing or unsupported facts are
  unknown; green is not currently used. These are demonstration thresholds,
  not validated fraud policy.

## Current implementation

- Python/FastAPI serves a browser UI and streams source results. Users can
  search by a company name **or** registration number; name results require
  explicit selection. Entering both identifiers together is not implemented.
- Companies House provides company details, the first 10 filings, and the
  first 10 officers. The UI displays separate details, timeline and officer
  panels, plus source statuses and expandable report JSON. Its report header
  shows the registered name, registration number and official record link.
- The Model Risks Report appears before source status. Its designation is
  derived from model output: potential risk findings or SFO leads classified
  as possible or unclear matches require investigation; otherwise no risk
  findings were identified in the supplied evidence. Pending or failed model
  runs have no designation. Source ticks indicate retrieval, not risk.
- GOV.UK Search provides up to 10 SFO case-page results using the registered
  name as a quoted phrase without a final company-type suffix. These are
  unverified leads, not confirmed company matches; they are displayed
  separately and sent to Claude for cautious interpretation. Each result
  must have exactly one cited interpretation, with an appended identity and
  wrongdoing caveat; the checks do not prove the explanation is supported.
- For returned officers, the app follows their linked Companies House
  appointments endpoints and reports **active appointment counts**, not
  distinct company counts. Counts include all officer roles and can include
  the researched company. Missing data, errors, timeouts and truncation are
  surfaced.
- Claude Haiku 4.5 structures a bounded snapshot of available evidence into
  versioned Pydantic JSON models. Evidence IDs and source types are checked,
  but valid references alone do not prove a claim is supported. Raw source
  facts remain visible if the model fails.
- Example rules: incorporation under one calendar month is red; one to under
  ten months is amber; ten months or more is unknown. Dissolved status is
  red; other statuses are unknown. Age is assessed using the report's UTC
  date. There is no overall risk score.
- Completeness is the percentage of five Companies House identity fields
  populated: name, number, status, incorporation date and address. It is not
  a risk score, source-coverage measure or factual-quality guarantee.
- The source budget is five seconds. A partial report is shown while Claude
  continues, with a 60-second model deadline and no automatic SDK retries.
  A reference-validation failure triggers one bounded corrective retry.
  Final reports are marked partial because there is no live media search.
  The target of results within 10 seconds has not been benchmarked.

## Verification and handoff

- The user verified that their live Companies House REST key works and that
  the earlier local app retrieved company data. The example registration
  number is `15259143` (Tunic & Co UK Limited).
- A live Claude fixture evaluation passed 25/25 checks across three fictional
  cases using fixture version 1.2, prompt 3.1 and Haiku 4.5, including SFO
  leads. This is a small targeted check, not a general model-quality assessment.
- Three live reports for the first Ethical Forestry name match succeeded with
  an SFO lead after the corrective-retry change; they took approximately 18,
  28 and 34 seconds. Outputs and latency remain variable.
- The earlier four-second model timeout was increased to 60 seconds with an
  early partial report. Live browser checks subsequently returned Claude
  reports for Tunic and the first Ethical Forestry match; the longer deadline
  can still be exceeded.
- After the SFO corrective-retry change, 26 automated tests passed, including
  model validation, timeout handling and stream cancellation.
- Keep keys out of chat and source control. The `agent` conda environment is
  available locally; each reviewer needs their own keys for live sources.

## Priorities next

1. Retest the report after changes using live sources when practical. Confirm
   the partial report appears, Claude eventually returns, and the UI shows
   evidence-backed output. Inspect errors without sharing credentials.
2. Measure time to useful source data and final report on several runs; assess
   whether the 10-second target is met in practice. Do not equate an early
   partial report with a completed LLM report.
3. Review the structured results and fixture evaluation for factual support,
   uncertainty, identity matching and misleading indicators. Improve tests or
   the prompt only where the evidence shows a problem.
4. Consider usability and gaps: name/number conflicts, filing-description
   enumeration codes, timeline and officer pagination, fixture/demo mode,
   and reviewer setup. Add FCA or Gazette only if time permits.

## Open decisions and limitations

- Confirm the exact report fields, evidence presentation and completeness
  definition are sufficient for the assignment.
- Decide whether to support both identifiers together and how to handle
  conflicting or trading names.
- Decide whether Docker or a fixture-only demo mode is worth including.
- Decide whether this working plan belongs in the final submission. The
  assignment file is intentionally ignored; do not commit it without permission.
- Broader live-source coverage, payee verification, production risk rules,
  high-volume scaling and multi-jurisdiction support are out of scope for now.
