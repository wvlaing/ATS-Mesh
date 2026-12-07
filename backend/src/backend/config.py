import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"
FRONTEND_DIR = REPO_ROOT / "frontend"
FRONTEND_DIST = FRONTEND_DIR / "dist"

# companies.json and filters.json ship in data/defaults/. If data/user/ has a file
# with the same name, that one is used instead, and edits are saved there.
DEFAULTS_DIR = DATA_DIR / "defaults"
USER_DIR = DATA_DIR / "user"


def _read_env(path: Path) -> dict[str, str]:
    """KEY = 'value' lines from a .env file."""
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            values[key.strip()] = value.strip().strip("'\"")
    return values


# .env wins over the shell, because some shells set HOST themselves.
_ENV = {**os.environ, **_read_env(REPO_ROOT / ".env")}

# Postgres. Anything left unset falls back to Postgres's own defaults
# (this machine, your Linux user, ~/.pgpass).
DB_NAME = _ENV.get("DB_NAME") or "jobsearch"
DB_CONNECT = {
    key: value
    for key, value in {
        "host": _ENV.get("HOST"),
        "port": _ENV.get("PORT"),
        "user": _ENV.get("POSTGRES_USER"),
        "password": _ENV.get("POSTGRES_PW"),
    }.items()
    if value
}

# The web server. 0.0.0.0 = reachable from other machines.
WEB_HOST = _ENV.get("ATS_MESH_HOST") or "0.0.0.0"
WEB_PORT = int(_ENV.get("ATS_MESH_PORT") or 8000)

# A refresh stops reading a newest-first site after this many saved jobs in a row.
STOP_AFTER_KNOWN = 50

# Jobs older than this are hidden (they stay in the database).
MAX_AGE_DAYS = 70


def settings_file(name: str) -> Path:
    """data/user/<name> if it exists, otherwise the default."""
    mine = USER_DIR / name
    return mine if mine.exists() else DEFAULTS_DIR / name
