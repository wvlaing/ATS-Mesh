import re
from collections.abc import Set

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter, split_locations
from backend.dates import eastern_date
from backend.models import Raw, RawJob

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

# Some boards (Cloudflare) put only "Hybrid" or "In-Office" in `location` and keep
# the real places in a metadata field. This is that field's default name; a company
LOCATION_FIELD = "Job Posting Location"

# A location made only of work-style words, with no place in it.
_VAGUE_RE = re.compile(
    r"^(?:[\s\-,/()]*(?:remote|hybrid|on-?\s?site|in[- ]?office|distributed|flexible))+"
    r"[\s\-,/()]*$",
    re.IGNORECASE,
)


def _metadata_places(raw: Raw, field: str | int) -> list[str]:
    """The places listed in the job's metadata field, or [] if it has none."""
    for item in raw.get("metadata") or []:
        name = str(item.get("name") or "")
        if item.get("id") == field or name.casefold() == str(field).casefold():
            value = item.get("value")
            values = value if isinstance(value, list) else [value]
            return [p for v in values if isinstance(v, str) for p in split_locations(v)]
    return []


def job_locations(raw: Raw, field: str | int = LOCATION_FIELD) -> list[str]:
    """`location.name`, unless it names no place (Hybrid, In-Office, Remote...) and
    the metadata field does, in which case the metadata places win."""
    names = split_locations((raw.get("location") or {}).get("name"))
    if names and not all(_VAGUE_RE.match(n) for n in names):
        return names
    return _metadata_places(raw, field) or names


class Greenhouse(Adapter):
    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        """The job list only (no content=true, so no descriptions). Follows 'next'
        Link headers if present."""
        field = self.access.get("location_field", LOCATION_FIELD)
        jobs: list[RawJob] = []
        url: str | None = f"{BASE_URL}/{self.access['board_token']}/jobs"
        while url:
            r = await net.get(client, url)
            jobs += [
                self.job(
                    raw["id"],
                    raw["title"],
                    raw.get("absolute_url"),
                    job_locations(raw, field),
                    eastern_date(raw.get("first_published")),
                )
                for raw in r.json()["jobs"]
            ]
            url = r.links.get("next", {}).get("url")
        return jobs
