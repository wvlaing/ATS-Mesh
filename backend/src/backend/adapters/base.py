import asyncio
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable, Set

import httpx

from backend.config import STOP_AFTER_KNOWN
from backend.models import Company, RawJob

PAGES_AT_ONCE = 4


def split_locations(value: str | None) -> list[str]:
    """'New York, NY (HQ); Remote (Canada)' -> ['New York, NY (HQ)', 'Remote (Canada)']"""
    return [p.strip() for p in re.split(r"[;|]", value or "") if p.strip()]


class KnownRun:
    """The refresh stop rule, for sites that list newest first. Feed it job ids in
    order; True once STOP_AFTER_KNOWN in a row are ones we already have. On a full
    pull `known` is empty, so it never fires."""

    def __init__(self, known: Set[str]) -> None:
        self.known = known
        self.run = 0

    def reached(self, ids: Iterable[str]) -> bool:
        done = False
        for job_id in ids:
            self.run = self.run + 1 if job_id in self.known else 0
            done = done or self.run >= STOP_AFTER_KNOWN
        return done


class Adapter(ABC):
    """One way of reading one kind of careers site.

    Subclasses implement fetch_jobs and build every RawJob through `self.job`.
    Return everything the site lists; throwing jobs out is clean.py's work.
    `known` is the job ids already saved for this company (empty on a full pull).
    Only newest-first sites can use it to stop early.
    """

    def __init__(self, company: Company) -> None:
        self.company = company
        self.access = company["access"]
        self.listed = 0  # jobs newest_first has gone through

    def job(
        self,
        job_id: object,
        title: str,
        url: str | None,
        locations: Iterable[str | None] = (),
        posted: str | None = None,
        work_mode: str = "",
    ) -> RawJob:
        return RawJob(
            ats=self.company["ats"],
            company_name=self.company["name"],
            ats_job_id=str(job_id),
            title=title.strip(),
            url=url,
            locations=list(
                dict.fromkeys(p for p in locations if p)
            ),  # dedupe, keep order
            posted=posted,
            work_mode=work_mode,
        )

    async def newest_first[T](
        self,
        fetch: Callable[[int], Awaitable[list[T]]],
        job_id: Callable[[T], object],
        known: Set[str],
    ) -> AsyncGenerator[list[T]]:
        """Yield the jobs of page 0, 1, 2, ... until the list ends (an empty or
        repeated page) or the stop rule fires. A failure after the first page ends
        the walk and keeps what was read."""
        stop = KnownRun(known)
        listed: set[str] = set()
        page = 0
        while True:
            batch = await asyncio.gather(
                *(fetch(p) for p in range(page, page + PAGES_AT_ONCE)),
                return_exceptions=True,
            )
            for rows in batch:
                if isinstance(rows, BaseException):
                    if page == 0:
                        raise rows
                    print(
                        f"{self.company['name']}: page {page} failed ({rows!r}),"
                        " run a full pull later to get the rest"
                    )
                    return
                fresh = [r for r in rows if str(job_id(r)) not in listed]
                if not fresh:
                    return
                ids = [str(job_id(r)) for r in fresh]
                listed.update(ids)
                self.listed += len(ids)
                yield fresh
                if stop.reached(ids):
                    return
                page += 1

    @abstractmethod
    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]: ...
