# Company research prototype

A UK-first research prototype combining live Companies House records, GOV.UK
SFO case search and **simulated** adverse-media data. Claude structures an evidence snapshot into
a validated JSON report. Deterministic demonstration rules flag selected
facts. The application does not verify a bank account or decide whether a
payment is safe.

## Run locally

Requires Python 3.11+, a live Companies House REST API key, and an Anthropic
API key with access to `claude-haiku-4-5-20251001`. Use your own keys (the code expects them set as env variables; see below).

create a Python virtual environment with `python3 -m venv
.venv`, activate it with `source .venv/bin/activate`. Then:

```bash
python -m pip install -r requirements.txt
```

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

### 1. Search for a company

- Search registration number `15259143` for Tunic & Co UK Limited or
  `06455149` for Ethical Forestry Ltd.
- Alternatively, choose **Company name**, enter a name and select a match.
  The app shows up to 10 candidates so you can distinguish similar names.
  Check the registration number and address before selecting. (Search 
  "Ethical Forestry Ltd" for an example of choosing a match.)

Example reports and JSON snapshots show what to expect:

| Company | Report | JSON |
| --- | --- | --- |
| Tunic & Co UK Limited (`15259143`) | [PDF](demo_reports/TunicPay_example_report.pdf) | [JSON](demo_reports/tunicpay.json) |
| Ethical Forestry Ltd (`06455149`) | [PDF](demo_reports/EthicalForestryLtd_example_report.pdf) | [JSON](demo_reports/ethicalforestry.json) |

These are snapshots; live source data and model output can change between runs.

### 2. Follow the report as it loads

The UI progressively shows Companies House source status, company details,
filings and officer appointments. The report header shows the registered name
when available, the registration number and a link to the official Companies
House record.

The **Model Risks Report** appears first. It includes expandable evidence and
source links; the full structured JSON is available separately. Media
observations already covered by risk findings are omitted from the displayed
synthesis, but remain in the JSON.

> A source tick means data was retrieved; it does not mean that no risk was
> found.

### 3. Understand the report label

When the model completes, the UI shows **Requires Investigation** if it
identifies a potential risk finding or an SFO lead classified as a possible or
unclear match. Otherwise, it shows **No risk findings identified** in the
supplied evidence. There is no designation while the model is processing or
if it fails.

These labels are derived from model output. They are not a payment
recommendation, proof of wrongdoing, or a finding that the company is safe.
Unverified SFO leads require identity checks.

### SFO case search

- The app searches GOV.UK case pages using the registered company name as a
  quoted phrase, after removing a final Limited, Ltd, PLC or LLP suffix.
- It shows up to 10 results with links and descriptions. The source status
  links to the GOV.UK SFO case finder. No additional API key is required.
- Results are **unverified leads** and may be unrelated. Check the original
  case and company identity. A case may concern a victim, an individual, an
  allegation or a concluded matter.
- No results do not establish that no case exists. The search does not cover
  every SFO publication or all adverse media, and phrase searches can miss
  trading names and other variants.

### Simulated adverse media

- The `06455149` fixture contains a manually configured summary and link to
  the BBC article supplied for the demo. Check the original article and
  company identity.
- Tunic's fixture is empty; other company numbers have no configured fixture.
  **No live media search is performed**, and an empty fixture is not evidence
  that no adverse media exists.
- Because live media coverage is missing, every report is marked partial.
  Claude must cite each configured article in either a media observation or a
  risk finding. An article marked for potential risk review must appear in a
  risk finding. If Claude omits one, the app retries once and then reports an
  explicit error if the omission remains.

### Report JSON

The full report includes fields such as these (illustrative excerpt):

```json
{
  "schema_version": "3.0",
  "status": "partial",
  "model_status": "ok",
  "rules_version": "1.0"
}
```

## Architecture

### Request flow

```text
Browser → FastAPI → gather sources → build evidence and indicators → Claude
    ↑                                  ↓                             ↓
    └──────────── progressive source updates, partial and final report
```

1. The browser sends a report request and opens a server-sent event stream.
   Name searches require the user to select a Companies House match first.
2. The backend gathers the Companies House profile, first 10 officers, first
   10 filings and simulated media concurrently. Once the profile is available,
   it searches GOV.UK for SFO case pages using the registered name.
3. Source data is converted into evidence records with IDs and source links.
   Deterministic rules assess selected facts separately from Claude.
4. Claude receives a bounded evidence snapshot and returns a report matching
   the Pydantic schema.
5. The backend checks references and required coverage, then streams the
   completed report. If the model fails, the source data and indicators remain
   available.

### Sources and evidence

Companies House officer records are enriched using each officer's appointments
endpoint. The app reports active appointment counts, which include all roles
and may include the researched company; they are not counts of distinct
companies. Missing links, timeouts, truncated lists and individual lookup
failures are marked explicitly.

The SFO results are **unverified leads**. Claude classifies each as a possible,
unclear or unlikely match. The application requires one interpretation per
result, prevents SFO references from being presented as company timeline
events or risk findings, and appends an identity and wrongdoing caveat. Claude
is instructed to preserve whether a case describes an allegation, outcome,
victim or other role. An analyst must still verify the original case and
company identity.

### Claude and validation

Claude is asked to explain potential risks using evidence references. The
backend checks that cited evidence IDs exist and are from relevant source
types, and that every red or amber risk indicator is covered by a finding with
supporting references. Configured article fixtures must also be cited. These
checks do **not** prove that a statement is supported by its evidence or that
all risks were found. An empty synthesis does not mean the company is safe.

### Timing and resilience

- Source gathering has a five-second budget. Sources stream as they complete;
  timed-out sources are marked explicitly.
- After source gathering, the app sends a partial report while Claude
  continues, with a 60-second model deadline. Automatic SDK retries are
  disabled.
- If reference validation fails, the app asks for one corrected report and
  validates it again. A repeated failure is shown explicitly.
- The model input is capped at 24,000 bytes and output at 3,000 tokens per
  attempt. Timeouts preserve available source data.
- The final report records total processing duration. Name selection,
  browser/network overhead, provider latency and first-use structured-output
  preparation can exceed the 10-second target; no live latency benchmark is
  claimed. One live Tunic run returned a final report in 15.36 seconds, which
  does not establish typical latency.

Prompts, schema, model, fixture set and rules have version identifiers. The
SDK version in use does not expose a temperature argument for this API, so
structured outputs and fixtures reduce variability but do not eliminate it.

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
observations are supported. A run on 2026-12-22 with fixture version 1.2,
prompt 3.3 and model `claude-haiku-4-5-20251001` passed 25/25 completed checks
across three cases, with no case errors. This small synthetic sample is not a
general model-quality measurement; repeated outputs can vary.

## Limitations

Company names can be ambiguous and trading names may not match the register.
The UI requires user selection from up to 10 name-search matches. It does
not yet accept both identifiers together. Filing descriptions can be
Companies House enumeration codes rather than readable prose. Events and
officer lists are capped, and a filing date may differ from the date of the
underlying event. Companies House data can itself be incomplete.

General adverse media is not a live integration. There is no
cross-source identity verification, confirmation of payee, production risk
policy or automated decision. Live source changes and model variability can
change results, so repeated live runs are not guaranteed identical.

## Future improvements

### Technical improvements:


- Code could be more modular and streamlined - in particular adding a source requires updating the code in several places. A source registry with a consistent interface for each source would be much better for scaling up. 
- Similarly if co-development was planned on this repo then a pyproject.toml with the python version in it would help (it's just stated in the README at the moment).  
- The prototype only uses the first 10 company house filings at the moment to save time. This should be extended to the whole history - earlier filings could be very relevant too.
- The adverse media search is only simulated at the moment. No live search is performed. A future improvement would be to use a live search API (e.g. NewsAPI's Everything endpoint for a demo, or for a full product, a reputable/specialist provider - e.g. using Dow Jones data feeds & APIs.
- Currently I just have the running instructions and requirements in a README and a `requirements.txt`. It would be more reliable and reproducible to run the prototype with a docker file to build an image and run on a container - preferably with some tests upon initiation of the container to make sure the code runs as expected.

### LLM-related improvements:

- More directly check Claude's outputs to objective source fields to audit output accuracy. Current checks are more focused on whether the source exists. In some cases Claude could hallucinate and it would go undetected! 
- Similar filings with similar names in similar locations seems sketchy - add in as to-do if I had more time.
- Make Claude aware that multiple filings for an officer might be a risk - probably including details of the filings to give it context in assessing risk. 
- I didn't really get very far with deterministic rules to help Claude. And perhaps these would have been better in a .md file or the prompt. 
- Byte and token limits are provisionally set to bound request size and generation during prototyping. They're not calibrated from measurements. Representative evidence payloads and report outputs (including large cases!) should be used in future to set appropriate budgets with sufficient headroom.
- The Claude risk report is often way over 10s, but at least the other sources populated well below 10s. The user can read through those while it waits for the report. But I might want to look at reducing Claude's time budget, streamlining the evidence that is provided to Claude to improve run time, and/or using a smaller model that may have a faster inference time.


### UI improvements:

- I haven't spent much time on the best UI display if no company is found. I'd want to make sure I was properly distinguishing between a genuine non match for companies house and e.g. a timeout or error. 
- The UI is very basic and is lacking visual cues on how to interpret the report quickly (e.g. colour coded risk ratings, panel design to lead the eye to the most important/summary information first and then to optional further details on individual sources).
- Loading wheels, or bars would help give the user an indication of how long they need to wait for an individual source or the report to load. 

### Source improvements:

There are many other sources that could be added to improve report coverage, including - for example - information from:

- The Financial Conduct Authority (UK independent financial services regulator)
- The Gazette (UK government's official public record)
- The UK Sanctions List (people, entities and ships designated/specified under the Sanctions and Anti-Money Laundering Act 2018)
- UK Govt Bankruptcy and Insolvency Register (disqualified directors register)
- Competition and Markets Authority


### Non-functional improvements:

- Keys are supplied through environment variables and used server-side. In production, I’d consider a managed secrets service, access controls and log redaction.
