import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = REPO_ROOT / "data"

# companies.json and filters.json ship in data/defaults/. If data/user/ has a file
# with the same name, that one is used instead, and edits are saved there.
DEFAULTS_DIR = DATA_DIR / "defaults"
USER_DIR = DATA_DIR / "user"

# Which database to use. SQLite (a file) by default; for Postgres set
#   ATS_MESH_DB=postgresql://user:password@localhost/atsmesh
DATABASE_URL = os.environ.get("ATS_MESH_DB", f"sqlite:///{DATA_DIR / 'jobs.db'}")
USE_POSTGRES = DATABASE_URL.startswith(("postgresql://", "postgres://"))

# Jobs older than this are dropped. Age is days since posted, or since we first
# saw the job if the site gives no date. Adapters that read newest-first stop
# paging a week past it.
MAX_AGE_DAYS = 70
BUFFER = 7
CUTOFF_DAYS = BUFFER + MAX_AGE_DAYS

# Where scripts/serve.py listens. 127.0.0.1 is this machine only; use 0.0.0.0 on a
# server. Also settable with --host / --port.
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
HOST = os.environ.get("ATS_MESH_HOST", "127.0.0.1")
PORT = int(os.environ.get("ATS_MESH_PORT", "8000"))

# Drop jobs whose places are all known to be outside the US. A job with a US
# place, or one we can't place, is kept.
US_ONLY = True


def settings_file(name: str) -> Path:
    """data/user/<name> if it exists, otherwise the default."""
    mine = USER_DIR / name
    return mine if mine.exists() else DEFAULTS_DIR / name
