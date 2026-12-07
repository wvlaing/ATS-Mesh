from collections.abc import Set
from typing import Any

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.models import RawJob

URL = "https://www.atlassian.com/endpoint/careers/listings"


def keep(places: list[str]) -> bool:
    """US jobs, plus plain 'Remote - Remote' ones, unless they also list India."""
    if any("United States" in p for p in places):
        return True
    return "Remote - Remote" in places and not any("India" in p for p in places)


class Atlassian(Adapter):
    """One GET returns a plain list of every job (iCIMS behind the scenes)."""

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        r: httpx.Response = await net.get(client, self.access.get("portal", URL))
        jobs: list[RawJob] = []
        for raw in r.json():
            places: list[str] = [
                " ".join(p.split()) for p in raw.get("locations") or []
            ]  # their spacing is messy
            if not keep(places):
                continue
            post: Any = raw["portalJobPost"]
            jobs.append(
                self.job(
                    raw["id"],
                    raw["title"],
                    post["portalUrl"],
                    places,
                    (post.get("updatedDate") or "")[:10]
                    or None,  # edit date, closest they give
                )
            )
        return jobs
