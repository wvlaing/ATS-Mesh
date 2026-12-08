import json
import threading

from backend.config import USER_DIR, settings_file
from backend.models import Company

_LOCK = threading.Lock()  # keeps two toggles from overwriting each other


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
                USER_DIR.mkdir(parents=True, exist_ok=True)
                tmp = USER_DIR / "companies.json.tmp"
                text = json.dumps(data, indent=2, ensure_ascii=False)
                tmp.write_text(text + "\n", encoding="utf-8")
                tmp.replace(USER_DIR / "companies.json")
                return True
    return False
