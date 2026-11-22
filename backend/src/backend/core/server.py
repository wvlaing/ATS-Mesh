import threading
import traceback
from contextlib import asynccontextmanager, closing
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


def job_row(job: Job) -> dict[str, str | None]:
    return {
        "ats": job.ats,
        "company": job.company_name,
        "title": job.title,
        "url": job.url,
        "location": "; ".join(job.places),
        "work_mode": job.work_mode,
        # No date from the ATS: the day we first saw it.
        "posted": job.posted or job.first_seen[:10],
    }


class App:
    """The refresh state, plus the data the routes serve."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.done = 0
        self.total = 0
        self.error: str | None = None
        self.last_run: str | None = None
        self.last_new: int | None = None
        self.last_failed = 0

    @staticmethod
    def jobs() -> list[dict[str, str | None]]:
        with closing(db.connect()) as con:
            return [job_row(j) for j in db.load_kept(con)]

    def filters(self, kept: int | None = None) -> dict[str, Any]:
        """Every filter as a row for the Filters table. `kept` is set after an edit."""
        view = filter_rows(self._company_names())
        if kept is not None:
            view["kept"] = kept
        return view

    @staticmethod
    def _company_names() -> list[str]:
        return [c["name"] for c in load_companies()]

    def edit_filters(self, edit: FilterEdit) -> dict[str, Any]:
        """Add or delete one filter, then re-judge every stored job so the Home
        table matches. Raises FilterError for a bad edit."""
        edit_filter(
            edit.action,
            edit.applies_to,
            edit.type,
            edit.keyword,
            self._company_names(),
        )
        return self.filters(pipeline.refilter())

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "done": self.done,
                "total": self.total,
                "error": self.error,
                "last_run": self.last_run,
                "last_new": self.last_new,
                "last_failed": self.last_failed,
            }

    def start_refresh(self) -> bool:
        """Start a pull in the background. False if one is already running."""
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.done = self.total = 0
            self.error = None
        threading.Thread(target=self._refresh, name="refresh", daemon=True).start()
        return True

    def _progress(self, done: int, total: int) -> None:
        self.done, self.total = done, total

    def _refresh(self) -> None:
        error: str | None = None
        result: pipeline.PullResult | None = None
        try:
            result = pipeline.run(self._progress)
        except Exception as e:
            traceback.print_exc()
            error = f"{type(e).__name__}: {e}"
        with self._lock:
            self.running = False
            self.error = error
            self.last_new = result.new if result else None
            self.last_failed = result.failed if result else 0
            self.last_run = datetime.now(tz=EASTERN).strftime("%Y-%m-%d %H:%M")


state = App()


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


# Plain `def` routes: FastAPI runs them in a thread pool, which suits the blocking
# database and file work inside.
@app.get("/api/jobs")
def jobs():
    return state.jobs()


@app.get("/api/filters")
def get_filters():
    return state.filters()


@app.post("/api/filters")
def post_filters(edit: FilterEdit):
    return state.edit_filters(edit)


@app.get("/api/status")
def status():
    return state.status()


@app.post("/api/refresh")
def refresh():
    state.start_refresh()  # a no-op if one is already running
    return state.status()


# Last, so it only answers what the routes above don't: the built React app.
if HAS_PAGE:
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="web")
