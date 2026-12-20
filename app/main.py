from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.sources import SourceError, company_section, mock_adverse_media, search_companies
from app.pipeline import report_events


app = FastAPI(title="Company research prototype")
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/search")
async def search(q: str = Query(min_length=1, max_length=200)) -> dict:
    if not q.strip():
        raise HTTPException(status_code=422, detail="Enter a company name.")
    try:
        return await search_companies(q.strip())
    except SourceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/company/{company_number}/{section}")
async def get_company_section(
    company_number: str,
    section: Literal["profile", "officers", "filing-history", "adverse-media"],
) -> dict:
    if not company_number.isascii() or not company_number.isalnum() or len(company_number) > 12:
        raise HTTPException(status_code=422, detail="Invalid company number.")
    company_number = company_number.upper()
    if section == "adverse-media":
        return mock_adverse_media(company_number)
    try:
        return await company_section(company_number, section)
    except SourceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/report/{company_number}")
async def stream_report(company_number: str) -> StreamingResponse:
    if not company_number.isascii() or not company_number.isalnum() or len(company_number) > 12:
        raise HTTPException(status_code=422, detail="Invalid company number.")
    return StreamingResponse(
        report_events(company_number.upper()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
