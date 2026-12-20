# Company research prototype

An initial, UK-first source-gathering prototype. It looks up Companies House records and shows a
**simulated** adverse-media fixture. It does not perform a real news search or
make a risk decision. An empty mock fixture is not evidence that no adverse
coverage exists.

This is the first milestone, not the completed assignment: LLM structuring,
evaluation, a consolidated report schema, and broader coverage remain to be
built. FCA and Gazette integrations are future extensions.

## Run locally

Requires Python 3.11 or later and a live Companies House REST API key. To use
the existing `agent` conda environment:

```bash
conda activate agent
python -m pip install -r requirements.txt
```

Or create a virtual environment and install the same requirements:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

In the same terminal, enter the key without displaying it:

```bash
read -rs COMPANIES_HOUSE_API_KEY
export COMPANIES_HOUSE_API_KEY
echo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Paste the key and press Enter after the `read` command. Open
<http://127.0.0.1:8000>. To stop the server, press Ctrl+C; `unset
COMPANIES_HOUSE_API_KEY` removes the key from the terminal session.

Do not commit or share the key. Each reviewer needs their own key for live
lookups. The app currently reads only the environment variable; persistent
secret configuration has not been implemented.

## Try it

The default number, `15259143`, is the Tunic & Co UK Limited example in the
assignment. Select **Search** to load its company profile, officers, filing
history, and a labelled mock-media fixture. The empty mock fixture says
nothing about actual coverage. Alternatively select **Company name** and
choose a match; the search displays up to 10 candidates.

The three Companies House sections load independently with an eight-second
timeout per request. Officers and filing history show the first 10 items
only; the returned metadata indicates whether more items exist. Raw JSON
is shown for transparency in this initial milestone.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests simulate Companies House responses and require no API key or internet.
They do not demonstrate live Companies House connectivity.

## Design and limitations

FastAPI serves the browser and exposes separate endpoints for search, company
data, and the mock source. The browser requests each section concurrently and
displays its success or error independently. Companies House credentials stay
on the server. Search by name requires the user to select a result rather
than silently assuming an identity.

The simulated source is keyed by company number. The Tunic fixture is empty;
other companies have no configured fixture.
Results are not comprehensive, source data can change, and there is no
guarantee that all live requests finish within 10 seconds. We have not yet
measured latency. A trading name may not match the registered name. No
director appointment counts, cross-source identity verification, automatic
risk score, or legal conclusions are provided.
