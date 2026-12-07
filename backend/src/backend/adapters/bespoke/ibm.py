from collections.abc import Set
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.dates import epoch_ms_date
from backend.models import Raw, RawJob

API_URL = "https://www-api.ibm.com/search/api/v2"
COUNTRY = "United States"  # "" = no country filter
PAGE_SIZE = 30  # what the site asks for; the server's maximum is untested
# 17 = Hybrid/Remote, 19 = location
SOURCE: list[str] = ["title", "url", "field_keyword_17", "field_keyword_19"]


def job_id(raw: Raw) -> str:
    """The jobId from the link (the number IBM shows), else the _id hash."""
    url = raw["_source"].get("url")
    return str(parse_qs(urlparse(url or "").query).get("jobId", [raw["_id"]])[0])


def posted_date(raw: Raw) -> str | None:
    """The search sorts on dcdate, and each hit's first sort value is that date in
    epoch milliseconds, so the date comes with the list and needs no detail page."""
    sort = raw.get("sort") or []
    return epoch_ms_date(sort[0] if sort else None)


class IBM(Adapter):
    """POST search, 30 a page, newest first (dcdate desc)."""

    def _body(self, offset: int) -> Raw:
        """Elasticsearch-style search, without facet aggregations."""
        country = self.access.get("country", COUNTRY)
        must: list[dict[str, dict[str, Any]]] = (
            [{"term": {"field_keyword_05": country}}] if country else []
        )
        return {
            "appId": "careers",
            "scopes": ["careers2"],
            "query": {"bool": {"must": []}},
            "post_filter": {"bool": {"must": must}},
            "size": PAGE_SIZE,
            "from": offset,
            "sort": [{"dcdate": "desc"}, {"_score": "desc"}],
            "lang": "zz",
            "localeSelector": {},
            "sm": {"query": "", "lang": "zz"},
            "_source": SOURCE,
        }

    async def _page(self, client: httpx.AsyncClient, page: int) -> list[Raw]:
        r: httpx.Response = await net.post(
            client, API_URL, json=self._body(page * PAGE_SIZE)
        )
        return r.json()["hits"]["hits"]

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        jobs: list[RawJob] = []
        pages = self.newest_first(lambda page: self._page(client, page), job_id, known)
        async for postings in pages:
            jobs += [
                self.job(
                    job_id(raw),
                    raw["_source"]["title"],
                    raw["_source"].get("url"),
                    [raw["_source"].get("field_keyword_19")],
                    posted_date(raw),
                )
                for raw in postings
            ]
        return jobs
