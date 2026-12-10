"""One-time cleanup: delete saved jobs posted after today.

uv run python scripts/delete_future_jobs.py
"""

from backend.dates import today

from backend import db

with db.connect() as con:
    now = today().isoformat()
    # clean_jobs first: it blanks future dates, so go by what raw_jobs has
    con.execute(
        "DELETE FROM clean_jobs c USING raw_jobs r"
        " WHERE c.company_name = r.company_name AND c.ats_job_id = r.ats_job_id"
        " AND r.posted > %s",
        (now,),
    )
    deleted = con.execute("DELETE FROM raw_jobs WHERE posted > %s", (now,)).rowcount

print(f"Deleted {deleted} jobs posted after {now}")
