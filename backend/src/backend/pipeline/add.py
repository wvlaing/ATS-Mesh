"""Add a company from a name and a job link: find its ATS, check that jobs come
back, then save it to companies.json along with those jobs."""

import asyncio

import httpx

from backend import db
from backend.adapters import ADAPTERS
from backend.companies import add_company, load_companies
from backend.models import Company, RawJob
from backend.pipeline import clean, detect
from backend.pipeline.pull import HEADERS

MIN_JOBS = 3  # fewer than this doesn't prove we found the right board
CLEAR_JOBS = 10  # two boards both above this: can't tell which is theirs
UNKNOWN = "Unable to determine ATS. Contact me to work through it."


class AddError(ValueError):
    """Why the company wasn't added; the message is shown on the page."""


async def _fetch(company: Company) -> list[RawJob]:
    async with httpx.AsyncClient(
        headers=HEADERS, timeout=30, follow_redirects=True
    ) as client:
        jobs = await ADAPTERS[company["ats"]](company).fetch_jobs(client, set())
    return list({j.ats_job_id: j for j in jobs}.values())


def add(name: str, url: str) -> str:
    """Blocking. Returns the success message, or raises AddError."""
    name, url = " ".join(name.split()), url.strip()
    if not name:
        raise AddError("Enter a company name")
    if not url.lower().startswith(("http://", "https://")):
        raise AddError("The link must start with http:// or https://")
    if any(c["name"].casefold() == name.casefold() for c in load_companies()):
        raise AddError(f"{name} is already in the list")

    try:
        hits, page_url = detect.detect(url)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise AddError(f"Couldn't open that link ({type(e).__name__})") from e

    found = []  # (jobs, hit, company) for every board that answered
    for hit in hits:
        access = detect.settings(hit, page_url)
        if hit.ats not in ADAPTERS or not access:
            continue
        company: Company = {"name": name, "ats": hit.ats, "access": access}
        try:
            found.append((asyncio.run(_fetch(company)), hit, company))
        except Exception as e:  # a wrong guess fails in all sorts of ways
            print(f"{name}: {hit.ats} failed ({e!r})")

    if sum(len(jobs) > CLEAR_JOBS for jobs, _, _ in found) > 1:
        raise AddError(UNKNOWN)
    jobs, hit, company = max(found, key=lambda f: len(f[0]), default=([], None, None))

    if len(jobs) < MIN_JOBS:
        if other := next((h for h in hits if h.ats not in ADAPTERS), None):
            portal = (detect.settings(other, page_url) or {}).get("portal")
            raise AddError(
                f"Company uses {other.ats} ATS, this application does not yet"
                " support that" + (f" ({portal})" if portal else "")
            )
        if found:
            raise AddError(
                f"Looks like {hit.ats}, but only {len(jobs)} jobs came back, so it"
                " wasn't added. Contact me to work through it."
            )
        if hits and not detect.settings(hits[0], page_url):
            raise AddError(
                f"Looks like {hits[0].ats}, but couldn't find the board ID from that"
                " link. Contact me to work through it."
            )
        raise AddError(UNKNOWN)

    for c in load_companies():  # the same board under another name
        same = all(c["access"].get(k) == v for k, v in company["access"].items())
        if c["ats"] == company["ats"] and same:
            raise AddError(f"That board is already in the list as {c['name']}")

    add_company(name, company["ats"], company["access"])
    db.save_raw(jobs)
    clean.rebuild()
    message = f"Added {name} ({company['ats']}), {len(jobs)} jobs found."
    if detect.name_mismatch(name, hit):
        message += " Check them: the board's ID doesn't look like the company name."
    return message
