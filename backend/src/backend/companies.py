import json
import threading
from pathlib import Path

from backend.config import DEFAULTS_DIR, USER_DIR, settings_file
from backend.models import Company

_LOCK = threading.Lock()  # keeps two edits from overwriting each other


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

    Set "enabled": false in a company's access block to hide its jobs; it is still
    pulled. The company
    name is its identity in the database, so it can be used once, and renaming one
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
            companies.append({"name": name, "ats": ats, "access": access})
    return companies


def hidden_companies() -> set[str]:
    """Names with "enabled": false."""
    return {c["name"] for c in load_companies() if not c["access"].get("enabled", True)}


def set_enabled(name: str, enabled: bool) -> bool:
    """Show or hide a company, saved to data/user/companies.json. False if there
    is no such company."""
    with _LOCK:
        data = json.loads(settings_file("companies.json").read_text(encoding="utf-8"))
        for group in data["ats"].values():
            for company, access in group.items():
                if company.casefold() != name.casefold():
                    continue
                if enabled:
                    access.pop("enabled", None)
                else:
                    access["enabled"] = False
                _save(data)
                return True
    return False


def add_company(name: str, ats: str, access: dict[str, str]) -> None:
    """Append a company to data/user/companies.json."""
    with _LOCK:
        data = json.loads(settings_file("companies.json").read_text(encoding="utf-8"))
        data["ats"].setdefault(ats, {})[name] = access
        _save(data)


def add_missing_defaults() -> list[str]:
    """Copy companies that are in the default list but not in yours."""
    mine = USER_DIR / "companies.json"
    if not mine.exists():  # the default list is the one in use
        return []
    with _LOCK:
        data = json.loads(mine.read_text(encoding="utf-8"))
        have = {name.casefold() for group in data["ats"].values() for name in group}
        shipped = DEFAULTS_DIR / "companies.json"
        added = []
        for ats, group in json.loads(shipped.read_text(encoding="utf-8"))[
            "ats"
        ].items():
            for name, access in group.items():
                if name.casefold() not in have:
                    data["ats"].setdefault(ats, {})[name] = access
                    added.append(name)
        if added:
            _save(data)
    return added


def remove_company(name: str) -> None:
    """Take a company out of both the default list and yours."""
    with _LOCK:
        for path in (DEFAULTS_DIR / "companies.json", USER_DIR / "companies.json"):
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            found = False
            for group in data["ats"].values():
                for company in [c for c in group if c.casefold() == name.casefold()]:
                    del group[company]
                    found = True
            if found:
                _save(data, path)


def _save(data: dict, path: Path = USER_DIR / "companies.json") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    text = json.dumps(data, indent=2, ensure_ascii=False)
    tmp.write_text(text + "\n", encoding="utf-8")
    tmp.replace(path)


def pull_times() -> dict[str, float]:
    """{company name: seconds its last pull took}"""
    path = USER_DIR / "pull_times.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_pull_times(times: dict[str, float]) -> None:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    (USER_DIR / "pull_times.json").write_text(
        json.dumps(pull_times() | times, indent=2) + "\n", encoding="utf-8"
    )
