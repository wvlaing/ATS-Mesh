from dataclasses import dataclass, field
from typing import Any, TypedDict

type Raw = dict[str, Any]  # a decoded JSON object from a careers site


class Company(TypedDict):
    """One enabled entry from companies.json."""

    name: str
    ats: str
    access: Raw


@dataclass(slots=True)
class RawJob:
    """A posting as the site gave it. Identity is (company_name, ats_job_id)."""

    ats: str
    company_name: str
    ats_job_id: str
    title: str
    url: str | None = None
    locations: list[str] = field(default_factory=list)  # raw, as the ATS gave them
    posted: str | None = None  # YYYY-MM-DD, None when the site gives no date
    first_seen: str = ""  # '2026-09-03 1330 EDT', set when saved
    work_mode: str = ""  # whatever the adapter can tell, "" = unknown


@dataclass(slots=True)
class CleanJob:
    """A RawJob that survived cleanup."""

    ats: str
    company_name: str
    ats_job_id: str
    title: str  # work-mode clutter removed
    url: str | None = None
    places: list[str] = field(default_factory=list)  # `locations`, cleaned by places.py
    workplace: str = ""  # "Onsite" / "Remote" / "Hybrid" / "" (unknown)
    posted: str | None = None
    first_seen: str = ""
    original_title: str = ""  # from raw_jobs, so your title filters still see it all

    @property
    def date(self) -> str:
        """Posted date, or the day we first saw it."""
        return self.posted or self.first_seen[:10]
