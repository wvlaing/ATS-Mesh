"""All the SQL. Nothing else in the project talks to Postgres."""

from collections import defaultdict

import psycopg
from psycopg import sql

from backend.config import DB_CONNECT, DB_NAME
from backend.dates import timestamp, today
from backend.models import CleanJob, RawJob

TABLES = (
    """
    CREATE TABLE IF NOT EXISTS raw_jobs (
        ats          TEXT NOT NULL,
        company_name TEXT NOT NULL,
        ats_job_id   TEXT NOT NULL,
        title        TEXT NOT NULL,
        url          TEXT,
        locations    TEXT[] NOT NULL,
        posted       TEXT,              -- YYYY-MM-DD
        first_seen   TEXT NOT NULL,     -- '2026-09-03 1330 EDT'
        work_mode    TEXT NOT NULL,
        PRIMARY KEY (company_name, ats_job_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS clean_jobs (
        ats          TEXT NOT NULL,
        company_name TEXT NOT NULL,
        ats_job_id   TEXT NOT NULL,
        title        TEXT NOT NULL,
        url          TEXT,
        places       TEXT[] NOT NULL,
        workplace    TEXT NOT NULL,
        posted       TEXT,
        first_seen   TEXT NOT NULL,
        PRIMARY KEY (company_name, ats_job_id)
    )
    """,
)


def connect(dbname: str = DB_NAME, **options) -> psycopg.Connection:
    """Use as `with connect() as con:`, which commits and closes."""
    return psycopg.connect(dbname=dbname, connect_timeout=10, **DB_CONNECT, **options)


def ensure_database() -> bool:
    """Connect, creating the database if it isn't there. True if it was created."""
    try:
        connect().close()
        return False
    except psycopg.OperationalError as error:
        # Ask the server's built-in database whether ours exists.
        with connect("postgres", autocommit=True) as con:
            found = con.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)
            ).fetchone()
            if found:
                raise error  # it exists, so the problem is something else
            con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB_NAME)))
        return True


def ensure_tables() -> None:
    with connect() as con:
        for statement in TABLES:
            con.execute(statement)


def count_raw() -> int:
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM raw_jobs").fetchone()[0]


def raw_counts() -> dict[str, int]:
    """{company name: how many jobs we have saved}"""
    with connect() as con:
        rows = con.execute(
            "SELECT company_name, COUNT(*) FROM raw_jobs GROUP BY company_name"
        )
        return dict(rows.fetchall())


def delete_company(name: str) -> None:
    with connect() as con:
        for table in ("clean_jobs", "raw_jobs"):
            query = sql.SQL("DELETE FROM {} WHERE lower(company_name) = lower(%s)")
            con.execute(query.format(sql.Identifier(table)), (name,))


def known_ids(posted_after: str = "") -> dict[str, set[str]]:
    """{company name: the ats_job_ids we already have}, or with `posted_after`,
    only the ones dated later than that."""
    known: defaultdict[str, set[str]] = defaultdict(set)
    with connect() as con:
        rows = con.execute(
            "SELECT company_name, ats_job_id FROM raw_jobs"
            " WHERE %(after)s = '' OR posted > %(after)s",
            {"after": posted_after},
        )
        for company, job_id in rows.fetchall():
            known[company].add(job_id)
    return known


def save_raw(jobs: list[RawJob]) -> None:
    """Insert new jobs and update ones we have. first_seen never changes, and a
    missing value never replaces one we already had."""
    seen = timestamp()
    now = today().isoformat()
    rows = [
        (j.ats, j.company_name, j.ats_job_id, j.title, j.url, j.locations,
         j.posted, seen, j.work_mode, now)
        for j in jobs
    ]  # fmt: skip
    with connect() as con, con.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO raw_jobs (ats, company_name, ats_job_id, title, url,
                                  locations, posted, first_seen, work_mode)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (company_name, ats_job_id) DO UPDATE SET
                ats       = excluded.ats,
                title     = excluded.title,
                url       = excluded.url,
                locations = excluded.locations,
                -- a saved future date doesn't outrank a corrected one
                posted    = GREATEST(excluded.posted, CASE WHEN raw_jobs.posted <= %s
                                     THEN raw_jobs.posted END),
                work_mode = COALESCE(NULLIF(excluded.work_mode, ''), raw_jobs.work_mode)
            """,
            rows,
        )


def load_raw() -> list[RawJob]:
    with connect() as con:
        rows = con.execute(
            "SELECT ats, company_name, ats_job_id, title, url, locations, posted,"
            " first_seen, work_mode FROM raw_jobs"
        ).fetchall()
    return [RawJob(*row) for row in rows]


def replace_clean(jobs: list[CleanJob]) -> None:
    """Swap in a freshly built clean_jobs, all at once."""
    rows = [
        (j.ats, j.company_name, j.ats_job_id, j.title, j.url, j.places,
         j.workplace, j.posted, j.first_seen)
        for j in jobs
    ]  # fmt: skip
    with connect() as con, con.cursor() as cur:
        # one writer at a time; the web page can still read the old rows meanwhile
        cur.execute("LOCK TABLE clean_jobs IN EXCLUSIVE MODE")
        cur.execute("DELETE FROM clean_jobs")
        cur.executemany(
            "INSERT INTO clean_jobs (ats, company_name, ats_job_id, title, url,"
            " places, workplace, posted, first_seen)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            rows,
        )


def load_clean() -> list[CleanJob]:
    with connect() as con:
        rows = con.execute(
            "SELECT c.ats, c.company_name, c.ats_job_id, c.title, c.url, c.places,"
            " c.workplace, c.posted, c.first_seen, r.title"
            " FROM clean_jobs c JOIN raw_jobs r USING (company_name, ats_job_id)"
        ).fetchall()
    return [CleanJob(*row) for row in rows]
