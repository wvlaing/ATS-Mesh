import html
import re
import time
from collections.abc import Set
from typing import LiteralString, NamedTuple

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.models import RawJob

BASE = "https://www.kpmguscareers.com"
URL: LiteralString = (
    f"{BASE}/wp-content/themes/understrap-child-main/page-templates/google/get-jobs.php"
)
PARAMS: dict[str, str] = {
    "ajax": "1",
    "career-level-parents": "",
    "career-level": "",
    "order": "posted",  # newest first
}

ITEM_SPLIT = 'class="search--item'
JOB_ID_RE: re.Pattern[str] = re.compile(r'href="(/jobdetail/\?jobId=(\d+))[^"]*"')
TITLE_RE: re.Pattern[str] = re.compile(r'class="h4 mb-4">([^<]+)<')
# "Tax | Dallas, TX; New York, NY". The "3 Locations" div has no pipe, so it is skipped.
META_RE: re.Pattern[str] = re.compile(
    r'class="text-xs text-dark-grey">\s*([^<|]*?)\s*\|\s*([^<]*?)\s*<'
)


class Listing(NamedTuple):
    id: str
    path: str
    title: str
    places: list[str]


def clean(s: str) -> str:
    return " ".join(html.unescape(s).split())


def parse_rows(jobs_html: str) -> list[Listing]:
    rows: list[Listing] = []
    for chunk in jobs_html.split(ITEM_SPLIT)[1:]:
        href: re.Match[str] | None = JOB_ID_RE.search(chunk)
        title: re.Match[str] | None = TITLE_RE.search(chunk)
        if not (href and title):
            continue
        meta: re.Match[str] | None = META_RE.search(chunk)
        places: list[str] = [clean(p) for p in meta.group(2).split(";")] if meta else []
        rows.append(
            Listing(
                href.group(2),
                html.unescape(href.group(1)),
                clean(title.group(1)),
                places,
            )
        )
    return rows


class Kpmg(Adapter):
    """KPMG US careers: a PHP endpoint returning JSON with the job cards as an HTML
    string (postings.jobs), paged with spage=1, 2, ... and sorted newest first. The
    list has the title, id and every location, so there are no detail requests. It has
    no posted date, so `posted` is None and a job ages from the day we first saw it."""

    async def _rows(self, client: httpx.AsyncClient, page: int) -> list[Listing]:
        r: httpx.Response = await net.get(
            client, URL, params={**PARAMS, "spage": page, "_": int(time.time() * 1000)}
        )
        return parse_rows((r.json().get("postings") or {}).get("jobs") or "")

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        jobs: list[RawJob] = []
        pages = self.newest_first(
            lambda page: self._rows(client, page + 1), lambda r: r.id, known
        )
        async for rows in pages:
            jobs += [self.job(r.id, r.title, BASE + r.path, r.places) for r in rows]
        return jobs
