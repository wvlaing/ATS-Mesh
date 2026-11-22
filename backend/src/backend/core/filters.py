import json
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from backend.core.config import MAX_AGE_DAYS, US_ONLY, USER_DIR, settings_file
from backend.core.dates import today
from backend.core.models import Job, Raw
from backend.core.places import is_non_us

# Keys a company's block in filters.json may use.
COMPANY_KEYS = {"remove_locations", "exclude_title_words"}
GLOBAL = "All Companies"  # what the page calls the global_filters block
# What the page calls each kind of filter -> its key in filters.json.
TYPE_KEYS = {"title": "exclude_title_words", "location": "remove_locations"}
_LOCK = threading.Lock()  # keeps two edits from overwriting each other


class FilterError(ValueError):
    """A bad edit; the message is shown on the page."""


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


@dataclass(frozen=True, slots=True)
class Rules:
    """What one company's jobs are judged by."""

    remove_locations: frozenset[str] = frozenset()  # normalized places to drop
    title_words: tuple[str, ...] = ()  # casefolded; any one in a title drops the job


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


def _read() -> Raw:
    return json.loads(settings_file("filters.json").read_text(encoding="utf-8"))


def _write(data: Raw) -> None:
    """Edits always go to data/user/, so the default file is never touched."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    path = USER_DIR / "filters.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    tmp.replace(path)  # never leaves a half-written file behind


def load_filters() -> Filters:
    """global_filters apply to every job. Each block in company_filters adds its
    own remove_locations and exclude_title_words on top of them."""
    data = _read()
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
    """Why this job should be dropped, or None to keep it. A kept job has its
    places trimmed to the ones worth showing. Only places known to be outside the
    US are dropped; one we couldn't place stays."""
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


def _block_rows(applies_to: str, block: Raw) -> list[dict[str, str]]:
    return [
        {"applies_to": applies_to, "type": type_, "keyword": word}
        for type_, key in TYPE_KEYS.items()
        for word in sorted(
            block.get(key) or [], key=lambda w: (w.strip().casefold(), w)
        )
    ]


def filter_rows(company_names: Iterable[str]) -> Raw:
    """filters.json as flat rows for the Filters table: global first, then each
    company alphabetically. `companies` is every name "Applies to" can take."""
    data = _read()
    companies: Raw = data.get("company_filters") or {}
    rows = _block_rows(GLOBAL, data.get("global_filters") or {})
    for name in sorted(companies, key=str.casefold):
        rows.extend(_block_rows(name, companies[name] or {}))
    names = {_norm(n): n for n in [*company_names, *companies]}
    return {"rows": rows, "companies": sorted(names.values(), key=str.casefold)}


def edit_filter(
    action: str, applies_to: str, type_: str, keyword: str, company_names: Iterable[str]
) -> None:
    """Add or delete one filter and save it to data/user/filters.json. Raises
    FilterError if the edit makes no sense."""
    key = TYPE_KEYS.get(type_)
    if key is None:
        raise FilterError(f"Unknown type {type_!r}")
    if action not in {"add", "delete"}:
        raise FilterError(f"Unknown action {action!r}")
    if not keyword.strip():
        raise FilterError(
            "Keyword is empty"
        )  # (not stripped: " Speaking" is a real filter)

    with _LOCK:
        data = _read()
        company = None
        if _norm(applies_to) in {_norm(GLOBAL), "global"}:
            block = data.setdefault("global_filters", {})
        else:
            known = [*(data.get("company_filters") or {}), *company_names]
            company = next((n for n in known if _norm(n) == _norm(applies_to)), None)
            if company is None:
                raise FilterError(f"Unknown company {applies_to!r}")
            block = data.setdefault("company_filters", {}).setdefault(company, {})

        words: list[str] = block.setdefault(key, [])
        if action == "add":
            if any(w.casefold() == keyword.casefold() for w in words):
                raise FilterError("That filter is already there")
            words.append(keyword)
        elif keyword in words:
            words.remove(keyword)
        else:
            raise FilterError("That filter is no longer there")

        if not words:  # don't leave empty lists or blocks behind
            del block[key]
        if company and not block:
            del data["company_filters"][company]
        _write(data)
