# Company research prototype

A UK-first research prototype combining live Companies House records, GOV.UK
SFO case search and **simulated** adverse-media data. Claude structures an evidence snapshot into
a validated JSON report. Deterministic demonstration rules flag selected
facts. The application does not verify a bank account or decide whether a
payment is safe.

## Run locally

Requires Python 3.11+, a live Companies House REST API key, and an Anthropic
API key with access to `claude-haiku-4-5-20251001`. Use your own keys; never
commit them or paste them into an issue or chat.

```bash
conda activate agent
python -m pip install -r requirements.txt
```

Alternatively, create a Python virtual environment with `python3 -m venv
.venv`, activate it with `source .venv/bin/activate`, and install the same
requirements.

In the terminal used to start the server, set each key if it is not already
present:

```bash
read -rs COMPANIES_HOUSE_API_KEY
export COMPANIES_HOUSE_API_KEY
echo
read -rs ANTHROPIC_API_KEY
export ANTHROPIC_API_KEY
echo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

After each `read` command, paste the corresponding key and press Enter; input
is hidden. Open <http://127.0.0.1:8000>. Stop the server with Ctrl+C. The
environment variables last for that terminal session; `unset
COMPANIES_HOUSE_API_KEY ANTHROPIC_API_KEY` removes them sooner.

If the Anthropic key is missing or Claude fails, the UI shows the available
source data and an explicit model error. Search results and Companies House
data require the Companies House key. The server sends selected public
company facts, officer names and roles, filings, SFO case search results,
simulated media evidence, and source statuses to Anthropic. The registered company name is also sent
to GOV.UK for SFO case search. Check your organisation's data-handling requirements and
provider terms before using real company data.

## Try it

Search `15259143` for the Tunic & Co UK Limited example, or select **Company
name** and choose a candidate. The UI progressively shows Companies House
source status, details, filings and officer appointments. The report header
shows the registered name when available, the registration number and a link
to the official Companies House record. The Model Risks Report appears first,
with expandable evidence and source links; the full structured JSON remains
available separately. Source ticks indicate successful retrieval, not the
absence of risk.
Media observations whose evidence is already covered by risk findings are
not repeated in the displayed synthesis; they remain in the full JSON.

When the model completes, the UI labels the report **Requires Investigation**
if it identifies a potential risk finding or an SFO lead classified as a
possible or unclear match. Otherwise, it says **No risk findings identified**
in the supplied evidence. This designation is derived from the model's
output; it is not a payment recommendation, proof of wrongdoing, or a
finding that the company is safe. Unverified SFO leads require identity
checks. No designation is shown while the model is processing or if it fails.

The SFO section searches GOV.UK case pages using the registered company
name without a final Limited, Ltd, PLC or LLP suffix, as a quoted phrase.
It shows up to 10 results with links and descriptions, and links to the
GOV.UK SFO case finder from the source status. These are
unverified search leads and can be unrelated; check the original case and
company identity before drawing conclusions. A case may concern a victim,
an individual, an allegation or a concluded matter. A search with no results
does not establish that no case exists. This search does not cover every SFO
publication or all adverse media, and phrase search can miss trading names or
other variants. No additional API key is required.

The media fixture for Ethical Forestry Ltd (`06455149`) contains a
manually configured summary and link to the BBC article supplied for the
demo. Check the original article and company identity. Tunic's fixture is
empty; other company numbers have no configured fixture. **No live media
search is performed**. An empty fixture is not evidence that no adverse media
exists. Since live media coverage is missing, every report is marked partial.
The model must cite each configured article in either a media observation or
a risk finding; an article marked for potential risk review must be cited in
a risk finding. An omission causes a bounded retry and then an explicit error
if unresolved.

The report JSON includes fields such as the following (illustrative excerpt):

```json
{
  "schema_version": "3.0",
  "status": "partial",
  "model_status": "ok",
  "rules_version": "1.0"
}
```

## Architecture

The browser opens one server-sent event stream per report. The backend
fetches the profile, first 10 officers, first 10 filings, and mock media
concurrently. Once the profile is available, it searches the GOV.UK Search
API for SFO case pages using the registered name, within the same source
deadline. For each returned officer, it follows the linked Companies
House appointments endpoint and requests the number of active appointments.
Counts include all roles and may include the researched company; they are
not counts of distinct companies. Missing links, timeouts, truncated lists,
and individual count failures are marked explicitly.

Sources feed a single evidence snapshot with identifiers and source links.
The backend sends a bounded subset to Claude, requesting a Pydantic
schema through Anthropic structured outputs. Claude receives both source
evidence and the deterministic indicators, and explains potential risks
with evidence references. The backend checks that evidence IDs exist, match
the relevant source type, and that findings cover each red or amber
indicator with supporting references. These checks do **not** prove that
statements are supported by the evidence or that all risks were found.
An empty synthesis does not mean the company is safe.
Registry facts and the demonstration indicators are displayed independently
of Claude, so model failure doesn't hide successful source data.
SFO results are also sent to Claude as unverified leads. It interprets each
case separately as a possible, unclear or unlikely match, with a link to the
case. The application requires exactly one interpretation per supplied SFO
result, prevents those references from being presented as company timeline
events or risk findings, and appends an identity and wrongdoing caveat.
Claude is instructed to preserve allegations, case status and the roles of
victims or other parties, but these checks cannot guarantee its explanations
are factually supported. An analyst must verify the original case and identity.

The source gathering budget is five seconds. The app then presents a partial
report while Claude continues, with a 60-second model deadline and automatic
SDK retries disabled. If reference validation fails, the app requests one
corrected report within that deadline and validates it again; repeated
failures are shown explicitly. The final report records total processing duration.
Name selection, browser/network overhead, provider latency and first-use
structured-output preparation can exceed the 10-second target; no live
latency benchmark is claimed. One live Tunic run returned the final report
in 15.36 seconds; this single observation does not establish typical latency.
Timeouts preserve partial results. The model
evidence input is capped at 24,000 bytes and output at 3,000 tokens per attempt.
Prompts, schema, model, fixture set, and rules have version identifiers.
The SDK version in use does not expose a temperature argument for this API;
structured output and fixtures reduce variability but do not eliminate it.

## Indicators and completeness

The following illustrative rules are **not a validated fraud policy**:

| Fact | Demonstration rule |
| --- | --- |
| Incorporation age | Red under 1 calendar month; amber from 1 to under 10 calendar months; otherwise unknown |
| Company status | Red if dissolved; otherwise unknown |
| Missing or invalid fact | Unknown |

Age is calculated as of the report's UTC assessment date, with calendar
month boundaries. Unknown does not mean safe, and no green or overall risk
score is produced. No adverse-media rating is inferred from simulated data.

Completeness is the percentage of five Companies House profile fields
present: name, number, status, incorporation date, and registered address.
It measures available identity fields, not source coverage, factual
quality, risk, or confidence.

## Tests and evaluation

```bash
python -m unittest discover -s tests -v
```

The tests use mocked Companies House, GOV.UK and Anthropic responses; no keys or
network are required. They cover model schema calls, invalid evidence
references, rule boundaries, source errors, timeout and partial reports.

An optional small evaluation sends **fictional fixture data** to Anthropic
and incurs API usage:

```bash
python -m evaluation.run
```

It compares selected expected facts, evidence references, flagged indicator
coverage and SFO lead interpretations across three versioned cases and
reports individual checks. It is not a substitute for reviewing whether model
observations are supported. One run on 2026-12-20 with fixture version 1.2
and prompt 3.1 passed 25/25 checks.
This small synthetic sample is not a general model-quality measurement;
repeated outputs can vary.

## Limitations

Company names can be ambiguous and trading names may not match the register.
The UI requires user selection from up to 10 name-search matches. It does
not yet accept both identifiers together. Filing descriptions can be
Companies House enumeration codes rather than readable prose. Events and
officer lists are capped, and a filing date may differ from the date of the
underlying event. Companies House data can itself be incomplete.

General adverse media, FCA and Gazette are not live integrations. There is no
cross-source identity verification, confirmation of payee, production risk
policy or automated decision. Live source changes and model variability can
change results, so repeated live runs are not guaranteed identical.
