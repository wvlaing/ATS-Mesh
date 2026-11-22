import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from backend.core.config import DATABASE_URL, USE_POSTGRES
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


class Connection:
    """A SQLite or Postgres connection. The queries in this file are written with
    `?` placeholders; Postgres wants `%s`, so they're translated on the way in."""

    def __init__(self, raw) -> None:
        self.raw = raw

    def execute(self, sql: str, params=()):
        cur = self.raw.cursor()
        cur.execute(self._sql(sql), params)
        return cur

    def executemany(self, sql: str, rows) -> None:
        self.raw.cursor().executemany(self._sql(sql), rows)

    def commit(self) -> None:
        self.raw.commit()

    def close(self) -> None:
        self.raw.close()

    @staticmethod
    def _sql(sql: str) -> str:
        return sql.replace("?", "%s") if USE_POSTGRES else sql


def connect() -> Connection:
    if USE_POSTGRES:
        import psycopg

        con = Connection(psycopg.connect(DATABASE_URL))
    else:
        path = Path(DATABASE_URL.removeprefix("sqlite:///"))
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(path, timeout=30)
        raw.execute("PRAGMA journal_mode=WAL")  # the web page can read during a pull
        con = Connection(raw)
    con.execute(SCHEMA)
    con.commit()
    return con


def renormalize(con: Connection) -> None:
    """Redo `places` and `work_mode` for every job from its raw locations, so an
    edit to places.py reaches jobs that are already stored."""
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


def known_ids(con: Connection) -> dict[str, set[str]]:
    """{company name: ats_job_ids ever pulled}, filtered out or not. Adapters use
    it to skip jobs they already have."""
    known: defaultdict[str, set[str]] = defaultdict(set)
    for name, job_id in con.execute("SELECT company_name, ats_job_id FROM jobs"):
        known[name].add(job_id)
    return known


def add_jobs(con: Connection, jobs: list[Job]) -> None:
    """Insert jobs we haven't seen. Existing rows keep their first_seen so a job
    keeps aging, and only take a newer posted date."""
    seen = timestamp()
    rows = []
    for job in jobs:
        cleaned = normalize_locations(job.locations, job.title)
        rows.append(
            (
                job.company_name,
                job.ats_job_id,
                job.ats,
                job.title,
                job.url,
                json.dumps(job.locations, ensure_ascii=False),
                job.posted,
                seen,
                json.dumps(cleaned.places, ensure_ascii=False),
                cleaned.work_mode,
            )
        )
    con.executemany(
        "INSERT INTO jobs (company_name, ats_job_id, ats, title, url, locations, posted,"
        " first_seen, places, work_mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (company_name, ats_job_id) DO UPDATE SET posted = excluded.posted"
        " WHERE excluded.posted > jobs.posted",
        rows,
    )
    con.commit()


def load_jobs(con: Connection) -> list[Job]:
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
            first_seen,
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
            first_seen,
            reason,
            places,
            work_mode,
        ) in rows  # fmt: skip
    ]


def save_reasons(con: Connection, jobs: list[Job]) -> None:
    con.executemany(
        "UPDATE jobs SET reason = ? WHERE company_name = ? AND ats_job_id = ?",
        [(j.reason, j.company_name, j.ats_job_id) for j in jobs],
    )
    con.commit()


def load_kept(con: Connection) -> list[Job]:
    """Jobs that pass the filters right now, newest first. The web page and the
    Excel export both use this. A job with no posted date is dated by when we
    first saw it."""
    jobs = load_jobs(con)
    apply_filters(jobs, load_filters())
    kept = [j for j in jobs if not j.reason]
    kept.sort(key=lambda j: (j.posted or j.first_seen[:10], j.first_seen), reverse=True)
    return kept
