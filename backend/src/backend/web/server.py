import threading
import traceback
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.types import Scope

from backend import db
from backend.companies import hidden_companies, load_companies, set_enabled
from backend.config import FRONTEND_DIST
from backend.dates import EASTERN
from backend.models import CleanJob
from backend.pipeline import clean, pull
from backend.pipeline.view import FilterError, edit_filter, filter_rows, load_view

HAS_PAGE = (FRONTEND_DIST / "index.html").is_file()  # is the React app built?


class FilterEdit(BaseModel):
    """The body of POST /api/filters."""

    action: str  # "add" or "delete"
    applies_to: str
    type: str  # "title" or "location"
    keyword: str


class CompanyToggle(BaseModel):
    """The body of POST /api/companies."""

    name: str
    enabled: bool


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


def job_row(job: CleanJob) -> dict[str, str | None]:
    return {
        "ats": job.ats,
        "company": job.company_name,
        "title": job.title,
        "url": job.url,
        "location": "; ".join(job.places),
        "work_mode": job.workplace,
        "posted": job.date,
    }


def filters_view(kept: int | None = None) -> dict[str, Any]:
    """The Filters table. `kept` is only sent after an edit."""
    view = filter_rows(c["name"] for c in load_companies())
    view["configured"] = [c["name"] for c in load_companies()]  # these get a toggle
    view["disabled"] = sorted(hidden_companies())
    if kept is not None:
        view["kept"] = kept
    return view


def start_pull(full: bool = False) -> None:
    """Run a pull in the background, unless one is already going."""
    with _lock:
        if refresh_state.running:
            return
        refresh_state.running = True
        refresh_state.done = refresh_state.total = 0
        refresh_state.error = None
    threading.Thread(target=_run_pull, args=(full,), daemon=True).start()


def _run_pull(full: bool) -> None:
    error = None
    result = None
    try:
        result = pull.run(full, _progress)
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
    if db.count_raw():
        print(f"{clean.rebuild()} clean jobs ready.")
    else:
        print("No jobs saved yet: running a full pull in the background.")
        start_pull(full=True)
    yield


app = FastAPI(title="ATS Mesh", lifespan=lifespan)


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Refuse a POST sent from some other website's page."""
    origin = request.headers.get("origin")
    if (
        request.method == "POST"
        and origin
        and urlparse(origin).netloc != request.headers.get("host")
    ):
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
    return [job_row(j) for j in load_view()]


@app.get("/api/filters")
def get_filters():
    return filters_view()


@app.post("/api/filters")
def post_filters(edit: FilterEdit):
    names = [c["name"] for c in load_companies()]
    edit_filter(edit.action, edit.applies_to, edit.type, edit.keyword, names)
    return filters_view(len(load_view()))


@app.post("/api/companies")
def post_company(toggle: CompanyToggle):
    if not set_enabled(toggle.name, toggle.enabled):
        raise FilterError(f"Unknown company {toggle.name!r}")
    return filters_view(len(load_view()))


@app.get("/api/status")
def status():
    with _lock:
        return asdict(refresh_state)


@app.post("/api/refresh")
def refresh():
    start_pull()
    return status()


class WebApp(StaticFiles):
    """The built React app. Vite puts a hash in every file name under /assets, so
    those can be cached for good. index.html is the one file whose name never
    changes, so the browser must re-check it each time or it keeps showing an old build."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if path.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


# Last, so it only answers what the routes above don't: the built React app.
if HAS_PAGE:
    app.mount("/", WebApp(directory=FRONTEND_DIST, html=True), name="web")
