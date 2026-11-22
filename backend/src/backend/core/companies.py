import json

from backend.core.config import settings_file
from backend.core.models import Company, Raw


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """json.loads silently keeps the last of two identical keys; fail instead."""
    seen: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise SystemExit(f"companies.json: {key!r} is listed twice in one block")
        seen[key] = value
    return seen


def load_companies() -> list[Company]:
    """companies.json is {"ats": {ats name: {company name: access info}}}.

    Set "enabled": false in a company's access block to skip it. The company name
    is its identity in the database, so it can be used once, and renaming one
    makes its jobs look new."""
    path = settings_file("companies.json")
    data = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates
    )
    companies: list[Company] = []
    owner: dict[str, str] = {}
    for ats, group in data["ats"].items():
        for name, access in group.items():
            if name in owner:
                raise SystemExit(
                    f"companies.json: {name!r} is under {owner[name]!r} and {ats!r}"
                )
            owner[name] = ats
            options: Raw = dict(access)
            if options.pop("enabled", True):
                companies.append({"name": name, "ats": ats, "access": options})
    return companies
