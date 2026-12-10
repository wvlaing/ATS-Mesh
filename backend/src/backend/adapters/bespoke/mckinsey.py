from collections.abc import Set

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.models import Raw, RawJob

API_URL = "https://gateway.mckinsey.com/apigw-x0cceuow60/v1/api/jobs/search"
JOB_URL = "https://www.mckinsey.com/careers/search-jobs/jobs/{}"
PAGE_SIZE = 20  # what the site asks for
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.mckinsey.com",
    "Referer": "https://www.mckinsey.com/careers/search-jobs",
}


class Mckinsey(Adapter):
    """McKinsey's own search API. It isn't sorted by date, so every page is read.
    The only date it has is the LinkedIn one, which most jobs lack, so `posted` is
    left empty."""

    async def _docs(self, client: httpx.AsyncClient, start: int) -> list[Raw]:
        params = {"pageSize": PAGE_SIZE, "start": start, "lang": "en"}
        r = await net.get(client, API_URL, params=params, headers=HEADERS)
        return r.json()["docs"] or []  # null past the last job

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        # Is `start` a page number or a job number? As a job number, asking for 2
        # begins one job later, with the first reply's second job.
        first = await self._docs(client, 1)
        second = await self._docs(client, 2)
        shifted = [d["jobID"] for d in first[1:2]] == [d["jobID"] for d in second[:1]]
        step = PAGE_SIZE if shifted else 1

        jobs: list[RawJob] = []
        pages = self.newest_first(
            lambda page: self._docs(client, 1 + page * step),
            lambda raw: raw["jobID"],
            set(),  # no stopping early
        )
        async for docs in pages:
            jobs += [self._parse(raw) for raw in docs]
        return jobs

    def _parse(self, raw: Raw) -> RawJob:
        # `cities` and `countries` are matching lists
        places = [
            f"{city}, {country}"
            for city, country in zip(
                raw.get("cities") or [], raw.get("countries") or [], strict=False
            )
        ]
        return self.job(
            raw["jobID"], raw["title"], JOB_URL.format(raw["friendlyURL"]), places
        )
