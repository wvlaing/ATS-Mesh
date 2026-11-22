import threading
import traceback
from contextlib import asynccontextmanager, closing
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.core import db, pipeline
from backend.core.companies import load_companies
from backend.core.config import FRONTEND_DIST
from backend.core.dates import EASTERN
from backend.core.filters import FilterError, edit_filter, filter_rows
from backend.core.models import Job

HAS_PAGE = (FRONTEND_DIST / "index.html").is_file()  # is the React app built?


class FilterEdit(BaseModel):
    """The body of POST /api/filters."""

    action: str  # "add" or "delete"
    applies_to: str
    type: str  # "title" or "location"
    keyword: str


@dataclass
class Refresh:
    """Progress of the pull started by the refresh button."""

    running: bool = False
    done: int = 0
    total: int = 0
    error: str | None = None
    last_run: str | None = None
    last_new: int | None = None
    last_failed: int = 0


refresh_state = Refresh()
_lock = threading.Lock()


def job_row(job: Job) -> dict[str, str | None]:
    return {
        "ats": job.ats,
        "company": job.company_name,
        "title": job.title,
        "url": job.url,
        "location": "; ".join(job.places),
        "work_mode": job.work_mode,
        "posted": job.posted or job.first_seen[:10],  # no date: the day we first saw it
    }


def filters_view(kept: int | None = None) -> dict[str, Any]:
    """The Filters table. `kept` is only sent after an edit."""
    view = filter_rows(c["name"] for c in load_companies())
    if kept is not None:
        view["kept"] = kept
    return view


def run_refresh() -> None:
    error = None
    result = None
    try:
        result = pipeline.run(_progress)
    except Exception as e:
        traceback.print_exc()
        error = f"{type(e).__name__}: {e}"
    with _lock:
        refresh_state.running = False
        refresh_state.error = error
        refresh_state.last_new = result.new if result else None
        refresh_state.last_failed = result.failed if result else 0
        refresh_state.last_run = datetime.now(tz=EASTERN).strftime("%Y-%m-%d %H:%M")


def _progress(done: int, total: int) -> None:
    refresh_state.done, refresh_state.total = done, total


@asynccontextmanager
async def lifespan(_: FastAPI):
    print(f"{pipeline.refilter()} jobs in the table.")
    if not HAS_PAGE:
        print("The web page isn't built: run `npm run build` in frontend/ (or `npm run dev` there).")
    yield


app = FastAPI(title="ATS Mesh", lifespan=lifespan)


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Refuse a POST sent from some other website's page."""
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"error": "cross-origin request"}, status_code=403)
    return await call_next(request)


# The page shows the "error" text of a failed request.
@app.exception_handler(FilterError)
async def bad_edit(_: Request, e: FilterError):
    return JSONResponse({"error": str(e)}, status_code=400)


@app.exception_handler(RequestValidationError)
async def bad_request(_: Request, e: RequestValidationError):
    return JSONResponse({"error": "bad request"}, status_code=400)


# Plain `def` routes run in FastAPI's thread pool, which suits the blocking
# database and file work inside.
@app.get("/api/jobs")
def jobs():
    with closing(db.connect()) as con:
        return [job_row(j) for j in db.load_kept(con)]


@app.get("/api/filters")
def get_filters():
    return filters_view()


@app.post("/api/filters")
def post_filters(edit: FilterEdit):
    names = [c["name"] for c in load_companies()]
    edit_filter(edit.action, edit.applies_to, edit.type, edit.keyword, names)
    return filters_view(pipeline.refilter())  # re-judge stored jobs so Home matches


@app.get("/api/status")
def status():
    with _lock:
        return asdict(refresh_state)


@app.post("/api/refresh")
def refresh():
    with _lock:
        if not refresh_state.running:
            refresh_state.running = True
            refresh_state.done = refresh_state.total = 0
            refresh_state.error = None
            threading.Thread(target=run_refresh, daemon=True).start()
    return status()


# Last, so it only answers what the routes above don't: the built React app.
if HAS_PAGE:
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="web")
