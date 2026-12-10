"""Step 1: adapters -> raw_jobs. Then step 2 (clean.py) rebuilds clean_jobs.

refresh: each site is read until we hit jobs we already have.
full:    everything is read again and existing rows are updated.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from backend import db
from backend.adapters import ADAPTERS
from backend.companies import load_companies, save_pull_times
from backend.dates import today
from backend.models import Company
from backend.pipeline import clean

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

type Progress = Callable[[int, int], None]


@dataclass(frozen=True, slots=True)
class PullResult:
    new: int  # jobs we had never seen
    failed: int  # companies that did not answer


async def _pull(full: bool, on_progress: Progress | None) -> PullResult:
    companies = load_companies()
    known = db.known_ids()
    future = db.known_ids(posted_after=today().isoformat())
    done = new = failed = 0
    times: dict[str, float] = {}

    async def one(client: httpx.AsyncClient, company: Company) -> None:
        nonlocal done, new, failed
        name = company["name"]
        saved = known.get(name, set())
        start = time.monotonic()
        try:
            adapter = ADAPTERS[company["ats"]](company)
            # A full pull tells the adapter we have nothing, so it never stops early.
            # Future-dated jobs sit at the top of newest-first sites, so they are
            # read again and never count towards stopping a refresh.
            skip = set() if full else saved - future.get(name, set())
            jobs = await adapter.fetch_jobs(client, skip)
            jobs = list({j.ats_job_id: j for j in jobs}.values())
            # saved company by company, so stopping halfway keeps what finished
            await asyncio.to_thread(db.save_raw, jobs)
        except Exception as e:  # one broken site must not sink the rest
            times[name] = round(time.monotonic() - start, 1)
            print(f"{name}: failed after {times[name]}s ({e!r})")
            failed += 1
        else:
            fresh = sum(j.ats_job_id not in saved for j in jobs)
            new += fresh
            times[name] = round(time.monotonic() - start, 1)
            # some adapters only return the new jobs, so count the listed ones too
            read = max(adapter.listed, len(jobs))
            print(f"{name}: {read} read, {fresh} new, {times[name]}s")
        done += 1
        if on_progress:
            on_progress(done, len(companies))

    async with httpx.AsyncClient(
        headers=HEADERS, timeout=30, follow_redirects=True
    ) as client:
        await asyncio.gather(*(one(client, c) for c in companies))
    save_pull_times(times)
    return PullResult(new, failed)


def run(full: bool = False, on_progress: Progress | None = None) -> PullResult:
    """Blocking; the server runs it in a thread."""
    print(f"Starting {'full pull' if full else 'refresh'}")
    result = asyncio.run(_pull(full, on_progress))
    kept = clean.rebuild()
    print(
        f"Done: {result.new} new, {kept} clean jobs, {result.failed} companies failed"
    )
    return result
