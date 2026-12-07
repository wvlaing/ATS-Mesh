from collections.abc import Set

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.models import Company, Raw, RawJob

API_PATH = "/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
EXPAND = "requisitionList.secondaryLocations"
PAGE_SIZE = 25  # what the site asks for; paging assumes the server honors it


def place(entry: str | Raw) -> str | None:
    """A secondary location may be a string or a dict with a name (unconfirmed)."""
    if isinstance(entry, dict):
        return entry.get("Name") or entry.get("LocationName")
    return entry


class Oracle(Adapter):
    def __init__(self, company: Company) -> None:
        super().__init__(company)
        self.host: str = (
            self.access["host"].strip().removeprefix("https://").rstrip("/")
        )
        self.site: str = self.access["site"]
        self.job_base = (
            f"https://{self.host}/hcmUI/CandidateExperience/en/sites/{self.site}/job"
        )

    def _url(self, offset: int) -> str:
        """Built by hand (not via params=) so the finder string goes out exactly the
        way the website sends it."""
        finder = (
            f"findReqs;siteNumber={self.site},limit={PAGE_SIZE},"
            f"sortBy=POSTING_DATES_DESC,offset={offset}"
        )
        if location_id := self.access.get("location_id"):
            finder += f",locationId={location_id}"
        if days := self.access.get("posted_within_days"):
            finder += (
                f",lastSelectedFacet=POSTING_DATES,selectedPostingDatesFacet={days}"
            )
        return f"https://{self.host}{API_PATH}?onlyData=true&expand={EXPAND}&finder={finder}"

    async def _postings(self, client: httpx.AsyncClient, offset: int) -> list[Raw]:
        """One page: the payload is a single item holding the jobs."""
        items = (await net.get(client, self._url(offset))).json().get("items") or []
        return (items[0].get("requisitionList") or []) if items else []

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        jobs: list[RawJob] = []
        pages = self.newest_first(
            lambda page: self._postings(client, page * PAGE_SIZE),
            lambda raw: raw["Id"],
            known,
        )
        async for postings in pages:
            jobs += [self._parse(raw) for raw in postings]
        return jobs

    def _parse(self, raw: Raw) -> RawJob:
        places = [raw.get("PrimaryLocation")]
        places += [place(s) for s in raw.get("secondaryLocations") or []]
        return self.job(
            raw["Id"],
            raw["Title"],
            f"{self.job_base}/{raw['Id']}",
            places,
            raw.get("PostedDate"),  # already a plain date
        )
