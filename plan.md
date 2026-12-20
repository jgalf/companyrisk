# Company risk research prototype: working plan

This is a working document for the take-home assignment. Proposed choices are
not final until agreed.

## Goal and constraints

Build a prototype that gathers and structures information useful for assessing
the risk of a company receiving a payment. It should accept a company name or
registration number, gather data from multiple internet sources, use an LLM to
produce consistently structured information, and provide a minimal UI.

The brief asks for results within 10 seconds in most cases, progressive
updates, reproducibility, a simple quality or completeness measure, and
extensible sources. It allows mocked sources and recommends spending no more
than 3-4 hours. The deliverables include runnable source code, a README, and
example inputs and outputs.

## Proposed product scope

- Start with UK companies; consider other jurisdictions only if time permits.
- Use live Companies House and mocked adverse-media results; FCA and Gazette
  remain possible extensions.
- Show evidence and potential risk indicators, not an automated payment
  decision or a claim that the company is safe or fraudulent.
- Make source failures, incomplete results, uncertain identity matches, and
  mocked data visible.
- Present Companies House data in separate company details, timeline, and
  officers panels.

## Current implementation

- The report stream gathers Companies House data and active appointment
  counts from each returned officer's linked appointments endpoint, with
  explicit list and count limitations.
- Claude structures a bounded evidence snapshot into a versioned schema;
  deterministic demonstration rules add risk indicators.
- Company details, timeline, officers, sources, and the report appear in
  separate panels.
- Demonstration age rules: red under one calendar month; amber from one to
  under ten calendar months; otherwise unknown. Dissolved status is red;
  other statuses remain unknown. These are not validated fraud policy.

## Proposed workflow

1. The user enters a company name, registration number, or both; jurisdiction
   defaults to GB.
2. Resolve the company against an authoritative registry. If several matches
   are plausible, let the user select one. Flag conflicting identifiers and
   allow the user to revise a search with no match.
3. Gather relevant information from independent sources concurrently, using
   timeouts and showing source-level progress.
4. Parse structured registry data deterministically. Use an LLM to structure
   unstructured evidence into a validated schema, with references and
   uncertainty.
5. Show a readable report and its underlying JSON. Clearly indicate when
   results are complete, partial, or failed.

Searching by a trading name may require additional evidence to establish the
link to a registered company; do not assume the names refer to the same entity.

## Candidate sources

| Source | Proposed use | Access and limitations to verify |
| --- | --- | --- |
| Companies House | UK company identity, status, incorporation, filings, and officers | Live REST key tested successfully; check pagination and current versus historical appointments |
| News or adverse-media search | Find potentially relevant coverage and scam reports | Agreed: use mocked search results, clearly labelled as synthetic |
| The Gazette | Possible insolvency and other official notices | Candidate mock; a notice needs careful matching to the correct company |
| FCA warnings | Possible regulatory warnings about relevant firms | Candidate mock; lack of a warning does not imply a firm is safe or regulated |
| Fixture or mocked source | Reproducible development and demonstration | Must be labelled clearly and not confused with live evidence |
| Trustpilot | Possible supplementary context | API access and terms; reviews do not establish misconduct |

Public UK company tax filings should not be assumed available. Avoid relying
on direct scraping of Google results. Any additional mocked sources and the
overall fallback strategy remain open. Synthetic allegations should use
fictional entities and must not be attributed to real companies.

## Proposed system design

- **UI:** A minimal browser interface served locally, with company selection,
  progressive source statuses, a report, and an expandable JSON view.
- **Backend:** Python and FastAPI are candidates; expose a simple interface
  for company identification, source retrieval, and report status.
- **Sources:** Each adapter returns evidence, provenance, retrieval time, and
  an explicit success, failure, or timeout status. Keep adding sources simple.
- **Report:** Use a versioned schema for company identity, facts, potential
  indicators, supporting evidence, source statuses, and completeness.
- **LLM:** Restrict it to supplied evidence, require schema-valid output, and
  treat retrieved content as untrusted data. Apply a guardrail such as input
  and output budgets. If model processing fails, retain verified source data
  and clearly mark the affected section unavailable.
- **LLM provider:** Anthropic Claude Haiku 4.5, using structured output and
  validation. A live run passed 14/14 checks on two fictional evaluation
  cases; the combined live Companies House flow and latency remain unverified.

These are recommendations, not settled technology or design decisions.

## Non-functional approach

- **Latency:** Run independent sources in parallel, set per-source timeouts,
  and measure time to useful results and completion. Aim for a useful result
  or explicitly partial report within 10 seconds in most cases; external
  services and interactive disambiguation can affect timing.
- **Reproducibility:** Version the schema and prompts, record model and
  retrieval details, use stable ordering and low-variance model settings
  where supported, and test with saved fixtures. Live sources and model
  responses can still change.
- **Evaluation:** Report field completeness separately from risk or
  confidence. Use a small set of labelled examples to check evidence support,
  identity handling, and failure cases.
- **Portability:** Document the Python version, dependencies, environment
  variables, and run commands. Consider a Dockerfile if time permits. Never
  store API keys in the repository.

## Proposed implementation order

1. Agree on identity matching, source access, and the report's scope.
2. Define the report schema and source interfaces, including failure states.
3. Build an end-to-end path with registry data and an unstructured second
   source or clearly labelled fixture.
4. Add progressive updates, timeouts, LLM validation, and partial-result
   handling.
5. Add focused tests and example inputs and outputs; document setup,
   architecture, measured behavior, trade-offs, and next steps in the README.

## Open decisions

- Which live sources and API credentials will be available to the reviewer?
- What Claude access, cost constraints, and measured latency are available?
- What should the exact report schema and completeness measure include?
- Should Docker and fixture-only demo mode be included in the initial scope?
- Should this working plan be committed or kept out of the final deliverable?
