import json
import os
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from backend.core.config import FILTERS_FILE, MAX_AGE_DAYS, US_ONLY
from backend.core.dates import today
from backend.core.models import Job, Raw
from backend.core.places import is_non_us

# Keys a company's block in filters.json may use (anything else is flagged).
COMPANY_KEYS = {"remove_locations", "exclude_title_words"}


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


@dataclass(frozen=True, slots=True)
class Rules:
    """What one company's jobs are judged by."""

    # Places (as the page shows them, e.g. "austin, tx, united states") to drop.
    remove_locations: frozenset[str] = frozenset()
    # Casefolded words; a job with any of them in its title is dropped.
    title_words: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Filters:
    default: Rules
    by_company: dict[str, Rules]  # keyed by normalized company name

    def for_company(self, name: str) -> Rules:
        return self.by_company.get(_norm(name), self.default)


def _rules(locations: Iterable[str], words: Iterable[str]) -> Rules:
    return Rules(
        remove_locations=frozenset(_norm(x) for x in locations),
        title_words=tuple(w.casefold() for w in words if w.strip()),
    )


def load_filters() -> Filters:
    """filters.json has "global_filters" (applies to every job) and
    "company_filters" (one block per company name, layered on top of the global
    ones): remove_locations and exclude_title_words add to the global lists.
    Whether non-US jobs are dropped is the US_ONLY setting in config.py."""
    if not FILTERS_FILE.exists():
        return Filters(Rules(), {})
    data: Raw = json.loads(FILTERS_FILE.read_text(encoding="utf-8"))
    glob: Raw = data.get("global_filters") or {}
    locations: list[str] = glob.get("remove_locations") or []
    words: list[str] = glob.get("exclude_title_words") or []

    by_company: dict[str, Rules] = {}
    for name, block in (data.get("company_filters") or {}).items():
        block = block or {}
        for key in block.keys() - COMPANY_KEYS:
            print(f"filters.json: {name!r} has an unknown key {key!r}, ignored")
        by_company[_norm(name)] = _rules(
            [*locations, *block.get("remove_locations", [])],
            [*words, *block.get("exclude_title_words", [])],
        )
    return Filters(_rules(locations, words), by_company)


def age_days(job: Job) -> int | None:
    """Days since the job was posted, or since we first saw it if it has no date."""
    try:
        return (today() - date.fromisoformat((job.posted or job.first_seen)[:10])).days
    except ValueError:
        return None


def drop_reason(job: Job, rules: Rules) -> str | None:
    """Why this job should be dropped, or None to keep it. A job that stays has
    its places trimmed to the ones worth showing.

    job.places is already clean (places.py did that when the job was stored), so
    US-only is just: drop places we KNOW are outside the US. A place we couldn't
    pin down stays, and so does a job with no places at all."""
    age = age_days(job)
    if age is not None and age > MAX_AGE_DAYS:
        return f"older than {MAX_AGE_DAYS} days"
    places = [
        p
        for p in job.places
        if _norm(p) not in rules.remove_locations and not (US_ONLY and is_non_us(p))
    ]
    if job.places and not places:
        return "not in the US"
    job.places = places
    if any(word in job.title.casefold() for word in rules.title_words):
        return "unwanted title"
    return None


def apply_filters(jobs: list[Job], filters: Filters) -> None:
    """Sets job.reason on every job (None = kept). Each job is judged by the global
    filters plus its own company's block, if it has one."""
    present = {_norm(j.company_name) for j in jobs}
    for name in filters.by_company.keys() - present:
        print(f"filters.json: no jobs from company {name!r} (check company_filters)")
    for job in jobs:
        job.reason = drop_reason(job, filters.for_company(job.company_name))


GLOBAL = "All Companies"  # what the page calls the global_filters block
# What the page calls each kind of filter -> the key it has in filters.json.
TYPE_KEYS = {
    "title": "exclude_title_words",
    "location": "remove_locations",
}
_LOCK = threading.Lock()  # prevents conflicting simultanious edits of the json


class FilterError(ValueError):
    """A bad edit; the message is shown to the person."""


def _read() -> Raw:
    if not FILTERS_FILE.exists():
        return {}
    return json.loads(FILTERS_FILE.read_text(encoding="utf-8"))


def _write(data: Raw) -> None:
    tmp = FILTERS_FILE.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    os.replace(tmp, FILTERS_FILE)  # never leaves a half-written file behind


def _block_rows(applies_to: str, block: Raw) -> list[dict[str, str]]:
    return [
        {"applies_to": applies_to, "type": type_, "keyword": word}
        for type_, key in TYPE_KEYS.items()
        for word in sorted(
            block.get(key) or [], key=lambda w: (w.strip().casefold(), w)
        )
    ]


def filter_rows(company_names: Iterable[str]) -> Raw:
    """filters.json as flat rows for the Filters table: Global first, then each
    company alphabetically. `companies` lists every name that can be used in
    "Applies to"."""
    data = _read()
    companies_block: Raw = data.get("company_filters") or {}
    rows = _block_rows(GLOBAL, data.get("global_filters") or {})
    for name in sorted(companies_block, key=str.casefold):
        rows.extend(_block_rows(name, companies_block[name] or {}))
    names = {_norm(n): n for n in company_names}
    names.update({_norm(n): n for n in companies_block})
    return {"rows": rows, "companies": sorted(names.values(), key=str.casefold)}


def edit_filter(
    action: str, applies_to: str, type_: str, keyword: str, company_names: Iterable[str]
) -> None:
    """Add or delete one filter in filters.json. Raises FilterError if it makes no
    sense (unknown company, duplicate, nothing to delete)."""
    key = TYPE_KEYS.get(type_)
    if key is None:
        raise FilterError(f"Unknown type {type_!r}")
    if action not in {"add", "delete"}:
        raise FilterError(f"Unknown action {action!r}")
    is_global = _norm(applies_to) in {_norm(GLOBAL), "global"}
    if not keyword.strip():
        raise FilterError("Keyword is empty")

    with _LOCK:
        data = _read()
        name = None
        if is_global:
            block: Raw = data.get("global_filters") or {}
            data["global_filters"] = block
        else:
            companies: Raw = data.get("company_filters") or {}
            name = next((n for n in companies if _norm(n) == _norm(applies_to)), None)
            if name is None:
                name = next(
                    (n for n in company_names if _norm(n) == _norm(applies_to)), None
                )
                if name is None:
                    raise FilterError(f"Unknown company {applies_to!r}")
                if action == "delete":
                    raise FilterError("Nothing to delete there")
            block = companies.get(name) or {}
            companies[name] = block
            data["company_filters"] = companies

        words: list[str] = block.get(key) or []
        if action == "add":
            if any(w.casefold() == keyword.casefold() for w in words):
                raise FilterError("That filter is already there")
            words.append(keyword)
        else:
            if keyword not in words:
                raise FilterError("That filter is no longer there")
            words.remove(keyword)
        if words:
            block[key] = words
        else:
            block.pop(key, None)

        if name and not block:  # don't leave empty company blocks behind
            del data["company_filters"][name]
        _write(data)
