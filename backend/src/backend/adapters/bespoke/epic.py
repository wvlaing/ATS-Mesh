import json
import re
from collections.abc import Set

import httpx

from backend.adapters import net
from backend.adapters.base import Adapter
from backend.models import Raw, RawJob

URL = "https://careers.epic.com/jobs/"
JOB_URL = "https://epic.avature.net/Careers/FolderDetail/{}/{}"
LOCATION = "Verona, WI"  # the page gives none; Epic hires on its campus there
HEADERS = {"Accept": "text/html"}

# The page's data arrives as JavaScript strings: self.__next_f.push([1, "..."])
CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,\s*("(?:[^"\\]|\\.)*")\]\)')


def value_of(data: str, key: str) -> object:
    """The JSON value that follows "key": in the page data."""
    start = data.index(f'"{key}":') + len(key) + 3
    return json.JSONDecoder().raw_decode(data, start)[0]


class Epic(Adapter):
    """Epic's careers page carries every position in its HTML, so one request gets
    them all. No posted date or location is given."""

    async def fetch_jobs(
        self, client: httpx.AsyncClient, known: Set[str]
    ) -> list[RawJob]:
        r = await net.get(client, URL, headers=HEADERS)
        data = "".join(json.loads(chunk) for chunk in CHUNK_RE.findall(r.text))
        positions: Raw = value_of(data, "avaturePositions")
        jobs: list[RawJob] = []
        for item in value_of(data, "allOpenJobs"):
            job_id = item["id"]
            if not (name := (positions.get(job_id) or {}).get("externalName")):
                continue
            slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")
            jobs.append(
                self.job(job_id, name, JOB_URL.format(slug, job_id), [LOCATION])
            )
        return jobs
