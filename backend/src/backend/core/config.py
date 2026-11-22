import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]  # the folder holding backend/, frontend/, data/

# Everything that is yours rather than code lives in data/: the database and the
# two JSON files you edit. (The examples are copied from data/examples/ on first run.)
DATA_DIR = REPO_ROOT / "data"
DB_PATH = DATA_DIR / "jobs.db"
COMPANIES_FILE = DATA_DIR / "companies.json"
FILTERS_FILE = DATA_DIR / "filters.json"
EXAMPLES_DIR = DATA_DIR / "examples"

# Jobs older than this are dropped from the sheet. Age is days since posted, or
# since we first saw the job when the site gives no date.
# Adapters that read newest-first stop paging once they pass this age (a week of
# buffer on top of MAX_AGE_DAYS).

MAX_AGE_DAYS = 70
BUFFER = 7
CUTOFF_DAYS = BUFFER + MAX_AGE_DAYS

# Where the API (and the built web page, if there is one) is served. Override with
# ATS_MESH_HOST / ATS_MESH_PORT or the --host / --port flags of scripts/serve.py. 127.0.0.1 means only
# this machine can reach it.
# The page is the React app in ../frontend; `npm run build` there fills dist/.
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
HOST = os.environ.get("ATS_MESH_HOST", "127.0.0.1")
PORT = int(os.environ.get("ATS_MESH_PORT", "8000"))

# True: drop jobs whose every place is known to be outside the US, and trim the
# non-US places off the rest. A job with a US place, or a place we can't identify,
# is kept either way.
US_ONLY = True


def ensure_settings() -> None:
    """First run: copy each example file into place if the real one is missing."""
    for real, example in (
        (COMPANIES_FILE, EXAMPLES_DIR / "example_companies.json"),
        (FILTERS_FILE, EXAMPLES_DIR / "example_filters.json"),
    ):
        if not real.exists():
            shutil.copyfile(example, real)
            print(
                f"Created {real.relative_to(REPO_ROOT)} from the example. Edit it to make it yours."
            )
