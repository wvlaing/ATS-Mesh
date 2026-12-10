"""Step 2: raw_jobs -> clean_jobs.

Tidies titles and locations and throws out what nobody here wants: outside the US,
contract/temporary, part-time, language-specific, intern/new grad. Personal
preferences belong in filters.json (see view.py), not here.
"""

import re

from backend import db
from backend.dates import today
from backend.models import CleanJob, RawJob
from backend.pipeline import places

# --- what gets thrown out (matched against the original title) ---------------
JUNK_TITLES = {
    "contract": r"\bcontractor\b|\bcontract\b(?!s|[\s-]+(?:manage|special|analyst|admin"
    r"|negotia|attorney|counsel|lifecycle|review|operations|coordinat|compliance))",
    "temporary": r"\btemporary\b|\btemp\b|\bseasonal\b|\bfixed[\s-]term\b",
    "part-time": r"\bpart[\s-]?time\b|\b[1-3]\d\+?[\s-]*(?:hours\b|hrs\b|hour[\s-]+(?:per[\s-]+)?week)",
    "language": r"\bbilingual\b|\bspanish\b|\b(?:portuguese|french|german|italian|dutch|mandarin"
    r"|cantonese|japanese|korean|arabic|hindi|polish|hebrew)[\s-]*speak(?:ing|er)\b",
    "intern / new grad": r"\bintern(?:s|ship)?\b|\bco-op\b|\bapprentice(?:ship)?\b|\bundergrad"
    r"|\b(?:recent|new|university|college)[\s-]+grad(?:uate)?s?\b|\bgraduate program",
}
_JUNK = {why: re.compile(p, re.I) for why, p in JUNK_TITLES.items()}

# A title naming one of these is abroad, unless the locations say it's in the US.
_ABROAD_TITLE = re.compile(
    r"\b(?:india|bangalore|bengaluru|hyderabad|pune|gurgaon|gurugram|noida|chennai|mumbai)\b",
    re.I,
)

# --- title tidying -----------------------------------------------------------
_MODE = r"(?:fully[\s-]+)?(?:remote|hybrid|on-?site|in[\s-]?office|work[\s-]from[\s-]home|wfh)"
_MODE_RE = re.compile(rf"\b{_MODE}\b", re.I)
# words that may sit next to a work mode without meaning anything
_FILLER = re.compile(
    r"\b(?:us|usa|u\.s\.|united states|only|position|role|based|eligible|opportunity"
    r"|work|schedule|or|and|in|\d+\s*days?(?:\s*(?:a|per)\s*week)?)\b",
    re.I,
)
_BRACKETS = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]")
_SEPARATOR = re.compile(r"(\s+[-\u2013\u2014|]\s+|\s*\|\s*|\s*,\s+)")


def _is_mode_note(text: str) -> bool:
    """True for 'Hybrid', 'Remote - US', 'Hybrid, Austin TX'; False for
    'Hybrid Cloud' or 'Remote Sensing'."""
    if not _MODE_RE.search(text):
        return False
    rest = _FILLER.sub(" ", _MODE_RE.sub(" ", text))
    return all(
        not part or places.is_known_place(part)
        for part in (p.strip(" .:+") for p in re.split(r"[,/;&|\-\u2013\u2014]", rest))
    )


def clean_title(title: str) -> str:
    """'Analyst (Hybrid)' / 'Remote - Analyst' / 'Analyst | Onsite' -> 'Analyst'"""
    text = _BRACKETS.sub(lambda m: "" if _is_mode_note(m[1]) else m[0], title)
    parts = _SEPARATOR.split(text)  # [text, separator, text, ...]
    # drop mode notes from the two ends only, never out of the middle of a name
    while len(parts) > 1 and _is_mode_note(parts[-1]):
        del parts[-2:]
    while len(parts) > 1 and _is_mode_note(parts[0]):
        del parts[:2]
    text = "".join(parts)
    text = re.sub(
        rf"^{_MODE}\s*:\s*|\s+-?\s*\b(?:fully remote|remote|hybrid|on-?site)$",
        "",
        text,
        flags=re.I,
    )
    return " ".join(text.split()).strip(" -|,:") or title


def clean_job(job: RawJob) -> CleanJob | None:
    """The cleaned job, or None to throw it out."""
    if any(rx.search(job.title) for rx in _JUNK.values()):
        return None

    found = places.normalize_locations(job.locations, f"{job.title} {job.work_mode}")
    in_us = [p for p in found.places if not places.is_non_us(p)]
    if found.places and not in_us:
        return None  # every location is abroad
    confirmed_us = any(p.endswith(places.US) for p in in_us)
    if _ABROAD_TITLE.search(job.title) and not confirmed_us:
        return None

    return CleanJob(
        ats=job.ats,
        company_name=job.company_name,
        ats_job_id=job.ats_job_id,
        title=clean_title(job.title),
        url=job.url,
        places=in_us,
        workplace=places.work_mode(job.work_mode) or found.work_mode,
        # a date in the future is a typo on their end: go by first_seen instead
        posted=job.posted if (job.posted or "") <= today().isoformat() else None,
        first_seen=job.first_seen,
    )


def rebuild() -> int:
    """Redo clean_jobs from raw_jobs, so rule changes reach old jobs too."""
    jobs = [c for job in db.load_raw() if (c := clean_job(job))]
    db.replace_clean(jobs)
    return len(jobs)
