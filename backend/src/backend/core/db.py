import json
import sqlite3
from collections import defaultdict

from backend.core.config import DB_PATH
from backend.core.dates import timestamp
from backend.core.filters import apply_filters, load_filters
from backend.core.models import Job
from backend.core.places import normalize_locations

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    company_name TEXT NOT NULL,
    ats_job_id   TEXT NOT NULL,
    ats          TEXT,
    title        TEXT,
    url          TEXT,
    locations    TEXT,   -- JSON list, as the ATS gave it
    places       TEXT,   -- JSON list, locations cleaned up by places.py
    work_mode    TEXT,   -- Onsite / Remote / Hybrid, '' = unknown
    posted       TEXT,   -- YYYY-MM-DD, fixed the first time we see the job
    first_seen   TEXT,   -- '2026-09-03 1330 EDT'
    reason       TEXT,   -- which filter dropped it; NULL = kept
    PRIMARY KEY (company_name, ats_job_id)
)
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")  # the web page can read during a pull
    con.execute(SCHEMA)  # does nothing if the table already exists
    columns = {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
    if "places" not in columns:  # a database from before places.py existed
        con.execute("ALTER TABLE jobs ADD COLUMN places TEXT")
        con.execute("ALTER TABLE jobs ADD COLUMN work_mode TEXT")
        renormalize(con)
    return con


def renormalize(con: sqlite3.Connection) -> None:
    """Redo `places` and `work_mode` for every job from its raw locations. This is
    how an edit to places.py (an OVERRIDES line, a new city) reaches old jobs."""
    rows = con.execute("SELECT company_name, ats_job_id, title, locations FROM jobs")
    updates = []
    for company, job_id, title, locations in rows.fetchall():
        result = normalize_locations(json.loads(locations), title or "")
        places = json.dumps(result.places, ensure_ascii=False)
        updates.append((places, result.work_mode, company, job_id))
    con.executemany(
        "UPDATE jobs SET places = ?, work_mode = ? WHERE company_name = ? AND ats_job_id = ?",
        updates,
    )
    con.commit()


def known_ids(con: sqlite3.Connection) -> dict[str, set[str]]:
    """{company name: ats_job_ids ever pulled}, filtered out or not. Adapters use
    it to skip jobs they've already got instead of re-fetching them."""
    known: defaultdict[str, set[str]] = defaultdict(set)
    for name, job_id in con.execute("SELECT company_name, ats_job_id FROM jobs"):
        known[name].add(job_id)
    return known


def add_jobs(con: sqlite3.Connection, jobs: list[Job]) -> None:
    """Insert jobs we've never seen; rows we have are left alone. That keeps posted
    and first_seen fixed, so a job keeps aging even though the site keeps saying
    'Posted 30+ Days Ago'."""
    seen = timestamp()
    cleaned = [normalize_locations(j.locations, j.title) for j in jobs]
    con.executemany(
        "INSERT INTO jobs (company_name, ats_job_id, ats, title, url, locations, posted,"
        " first_seen, places, work_mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(company_name, ats_job_id) DO UPDATE SET posted = excluded.posted"
        " WHERE excluded.posted > jobs.posted",
        [
            (
                j.company_name,
                j.ats_job_id,
                j.ats,
                j.title,
                j.url,
                json.dumps(j.locations, ensure_ascii=False),
                j.posted,
                seen,
                json.dumps(c.places, ensure_ascii=False),
                c.work_mode,
            )
            for j, c in zip(jobs, cleaned, strict=True)
        ],
    )
    con.commit()


def load_jobs(con: sqlite3.Connection) -> list[Job]:
    rows = con.execute(
        "SELECT ats, company_name, ats_job_id, title, url, locations, posted,"
        " first_seen, reason, places, work_mode FROM jobs"
    )
    return [
        Job(
            ats,
            company,
            job_id,
            title,
            url,
            json.loads(locations),
            posted,
            seen,
            reason,
            json.loads(places or "[]"),
            work_mode or "",
        )
        for (
            ats,
            company,
            job_id,
            title,
            url,
            locations,
            posted,
            seen,
            reason,
            places,
            work_mode,
        ) in rows
    ]


def save_reasons(con: sqlite3.Connection, jobs: list[Job]) -> None:
    con.executemany(
        "UPDATE jobs SET reason = ? WHERE company_name = ? AND ats_job_id = ?",
        [(j.reason, j.company_name, j.ats_job_id) for j in jobs],
    )
    con.commit()


def load_kept(con: sqlite3.Connection) -> list[Job]:
    """Jobs that pass the filters right now, newest first, with their places
    trimmed for display. The web page and the Excel export both read this, so they
    always agree. Rows with no posted date are dated by when we first saw them."""
    jobs = load_jobs(con)
    apply_filters(jobs, load_filters())
    kept = [j for j in jobs if not j.reason]
    kept.sort(key=lambda j: (j.posted or j.first_seen[:10], j.first_seen), reverse=True)
    return kept
