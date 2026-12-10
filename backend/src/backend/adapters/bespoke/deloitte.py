import asyncio
import html
import re
from collections.abc import Set
from datetime import date, timedelta
from typing import NamedTuple

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.config import MAX_AGE_DAYS
from backend.models import Company, RawJob

MAX_DAYS_DELOITTE = MAX_AGE_DAYS / 2

URL = "https://apply.deloitte.com/en_US/careers/SearchJobs/"
PAGE_SIZE = 10  # the site's page size, a bigger one is untested
DETAILS_AT_ONCE = 4
HEADERS = {"Accept": "text/html"}

ITEM_SPLIT = '<article class="article--result'
LINK_RE = re.compile(r'href="([^"]*/JobDetail/[^"]*?/(\d+))"[^>]*>(.*?)</a>', re.S)
# "Deloitte US | Deloitte Tax LLP | Multiple Locations", one <span> each
SUBTITLE_RE = re.compile(r'__subtitle">(.*?)</div>', re.S)
SPAN_RE = re.compile(r"<span[^>]*>(.*?)</span>", re.S)
COUNT_RE = re.compile(r"Same\s+job\s+available\s+in\s+(\d+)\s+locations?", re.I)
# from the JobPosting data in a job's page
DATE_RE = re.compile(r'"datePosted"\s*:\s*"(\d{4}-\d{2}-\d{2})')


class Listing(NamedTuple):
    id: str
    url: str
    title: str
    location: str


def clean(s: str) -> str:
    return " ".join(html.unescape(s).split())


def parse_list(page: str) -> list[Listing]:
    rows = []
    for chunk in page.split(ITEM_SPLIT)[1:]:
        if not (link := LINK_RE.search(chunk)):
            continue
        subtitle = SUBTITLE_RE.search(chunk)
        spans = SPAN_RE.findall(subtitle[1]) if subtitle else []
        rows.append(
            Listing(
                link[2],
                html.unescape(link[1]),
                clean(link[3]),
                clean(spans[-1]) if spans else "",
            )
        )
    return rows


def parse_locations(page: str) -> list[str]:
    """The lines under 'Same job available in N locations' on a job's own page."""
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I)
    # the heading may have tags around the number, so match it without them
    text = re.sub(r"</?(?:strong|b|em|span|a)\b[^>]*>", " ", text)
    text = re.sub(r"<[^>]+>", "\n", text)
    if not (found := COUNT_RE.search(text)):
        return []
    lines = (clean(line) for line in text[found.end() :].split("\n"))
    return [line for line in lines if "," in line][: int(found[1])]


class Deloitte(Adapter):
    """Deloitte's Avature pages: 10 jobs a page as HTML, newest first. Each new job's
    own page is opened for its posted date, and for the places when the list only
    says "Multiple Locations". Stops at jobs too old to be shown."""

    def __init__(self, company: Company) -> None:
        super().__init__(company)
        self.gate = asyncio.Semaphore(DETAILS_AT_ONCE)

    async def _rows(self, client: httpx.AsyncClient, page: int) -> list[Listing]:
        if page >= self.access.get("max_pages", float("inf")):  # for quick tests
            return []
        # httpx drops any ?query written into URL when params are given, so the sort
        # goes here. The first page takes `sort`; its "next" links use `jobSort`.
        params = {
            "sort": "date",
            "jobSort": "date",
            "jobRecordsPerPage": PAGE_SIZE,
            "jobOffset": page * PAGE_SIZE,
        }
        r = await net.get(client, URL, params=params, headers=HEADERS)
        rows = parse_list(r.text)
        if page == 0 and not rows:
            raise ValueError("no jobs found in Deloitte's search page")
        return rows

    async def _job(self, client: httpx.AsyncClient, row: Listing) -> RawJob | None:
        try:
            async with self.gate:
                r = await net.get(client, row.url, headers=HEADERS)
        except httpx.HTTPError as e:
            print(f"Deloitte: job {row.id} failed ({str(e).splitlines()[0]})")
            return None
        places = [row.location]
        if row.location == "Multiple Locations":
            places = parse_locations(r.text)
            if not places:
                print(f"Deloitte: no locations read for {row.url}")
        found = DATE_RE.search(r.text)
        return self.job(row.id, row.title, row.url, places, found[1] if found else None)

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        # Saved jobs are left out: the database keeps them as they are.
        cutoff = (date.today() - timedelta(days=MAX_DAYS_DELOITTE)).isoformat()
        jobs: list[RawJob] = []
        pages = self.newest_first(
            lambda page: self._rows(client, page), lambda r: r.id, known
        )
        async for rows in pages:
            new = [r for r in rows if r.id not in known]
            opened = await asyncio.gather(*(self._job(client, r) for r in new))
            found = [j for j in opened if j]
            jobs += found
            if new and not found:
                print("Deloitte: every job page on this list page failed, stopping")
                break
            if found and all(j.posted and j.posted < cutoff for j in found):
                break
        return jobs
