"""Pull jobs from every company, store them, and apply the filters.

Nothing in here knows about the web server or the command line, so either one
(or a scheduler later) can call it.
"""

import asyncio
from collections.abc import Callable, Set
from contextlib import closing
from dataclasses import dataclass

import httpx

from backend.adapters import ADAPTERS
from backend.adapters.base import Adapter
from backend.core import db
from backend.core.companies import load_companies
from backend.core.filters import apply_filters, load_filters
from backend.core.models import Company, Job
from backend.core.net import FETCH_ERRORS

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


@dataclass(frozen=True, slots=True)
class PullResult:
    new: int  # jobs we had never seen
    kept: int  # jobs that pass the filters, in total
    failed: int  # companies that did not answer


async def fetch_company(
    client: httpx.AsyncClient, company: Company, known: Set[str]
) -> list[Job] | None:
    """The company's jobs. None if it failed to answer. Never raises, so one
    failing company can't sink the rest."""
    name = company["name"]
    adapter = ADAPTERS.get(company["ats"])
    if adapter is None:
        print(f"{name}: no adapter for {company['ats']!r}, skipping")
        return []
    try:
        jobs = await adapter(company).fetch_jobs(client, known)
    except FETCH_ERRORS as e:
        print(f"{name}: failed ({e!r})")
        return None
    new = list({j.ats_job_id: j for j in jobs}.values())
    fresh = [j for j in new if j.ats_job_id not in known]
    if fresh:
        print(f"{name}: {len(fresh)} new")
    return new


async def pull(
    known: dict[str, set[str]], on_progress: Callable[[int, int], None] | None = None
) -> tuple[list[Job], int]:
    """Fetch every enabled company at once: (jobs, how many companies failed).
    `on_progress(done, total)` is called as each company finishes."""
    companies = load_companies()
    done = 0

    async def one(client: httpx.AsyncClient, company: Company) -> list[Job] | None:
        nonlocal done
        jobs = await fetch_company(client, company, known.get(company["name"], set()))
        done += 1
        if on_progress:
            on_progress(done, len(companies))
        return jobs

    async with httpx.AsyncClient(
        headers=HEADERS, timeout=30, follow_redirects=True
    ) as client:
        results = await asyncio.gather(*(one(client, c) for c in companies))
    return [job for jobs in results for job in jobs or []], results.count(None)


def refilter() -> int:
    """Re-clean every job's locations (so edits to places.py apply to old jobs) and
    re-judge it against filters.json and today's date, so edited filters (and the
    passing of time) apply too. Returns how many jobs are kept."""
    with closing(db.connect()) as con:
        db.renormalize(con)
        jobs = db.load_jobs(con)
        apply_filters(jobs, load_filters())
        db.save_reasons(con, jobs)
    return sum(not j.reason for j in jobs)


def run(on_progress: Callable[[int, int], None] | None = None) -> PullResult:
    """One full cycle: pull, store, filter. Blocking; run it in a thread from the
    server."""
    with closing(db.connect()) as con:
        known = db.known_ids(con)
    pulled, failed = asyncio.run(pull(known, on_progress))
    new = [j for j in pulled if j.ats_job_id not in known.get(j.company_name, ())]
    with closing(db.connect()) as con:
        db.add_jobs(con, pulled)  # also lets a newer posted date replace an older one
    kept = refilter()
    print(f"\n{len(new)} new jobs since last search, {kept} jobs after filtering")
    if failed:
        print(f"{failed} companies did not answer")
    return PullResult(new=len(new), kept=kept, failed=failed)
