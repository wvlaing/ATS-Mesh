# ATS Mesh

Pulls job listings from company career sites, filters out the ones you don't want, and
shows the rest in a web page (or an Excel file).

- `backend/`: Python. Fetches and filters jobs, stores them in a database, serves the API.
- `frontend/`: React web page.
- `scripts/`: the commands you run (`serve.py`, `pull.py`, `export_xlsx.py`).
- `data/`: your database and your companies/filters files.

## 1. Install (once)

You need [uv](https://docs.astral.sh/uv/) and Node.js.

```
cd backend && uv sync
cd ../frontend && npm install
cd ..
```

## 2. Pick a database

The database is chosen by one environment variable, `ATS_MESH_DB`.

| Setting | Database |
| --- | --- |
| Not set (default) | **SQLite**, stored in `data/jobs.db`. Nothing to install. |
| `postgresql:///dbname` | **Postgres** on the same machine, logging in as your Linux user. No password. |
| `postgresql://user@host/dbname` | **Postgres** on another machine. The password comes from `~/.pgpass` or `PGPASSWORD`, not from this setting. |

The database must already exist. Tables are created for you.

Postgres on the same server (no password anywhere):

```
sudo -u postgres createuser $USER
sudo -u postgres createdb -O $USER atsmesh
export ATS_MESH_DB=postgresql:///atsmesh
```

If you need a password, put it in `~/.pgpass` (`chmod 600`, one line: `host:5432:atsmesh:user:password`)
and leave it out of the URL. Never put it in the project folder.

To switch back to SQLite: `unset ATS_MESH_DB`.

Every time you start the server or run a pull, the first line printed says which one is in
use (`Database: SQLite (...)` or `Database: Postgres`). SQLite and Postgres each keep their
own jobs; switching does not copy anything over.

## 3. Run it

All commands are run from the project root.

### On your own computer

Build the page once, then start the server. It opens in your browser.

```
cd frontend && npm run build && cd ..
uv run --project backend python scripts/serve.py
```

Open http://127.0.0.1:8000 if it doesn't open by itself. Click the refresh button on the
page to pull jobs.

If you're editing the page itself, skip the build and run two terminals instead:

```
uv run --project backend python scripts/serve.py    # terminal 1: API on :8000
cd frontend && npm run dev                          # terminal 2: page on http://localhost:5173
```

### On a Linux server

Set the database, build the page, and listen on all interfaces:

```
export ATS_MESH_DB=postgresql:///atsmesh
cd frontend && npm run build && cd ..
uv run --project backend python scripts/serve.py --host 0.0.0.0 --no-browser
```

The page is then at `http://<server-address>:8000`. There is no login, so don't expose that
port to the internet; keep it on a private network or put it behind a VPN or reverse proxy
with authentication. To keep it running, use a systemd service that runs as your user, with
`Environment=ATS_MESH_DB=postgresql:///atsmesh` (no password in it).

### Without the website

```
uv run --project backend python scripts/pull.py          # pull and filter once, then exit
uv run --project backend python scripts/export_xlsx.py   # write jobs.xlsx to your Desktop
```

`pull.py` works well from cron or a systemd timer. API docs are at `/docs` while the server
is running (for example http://127.0.0.1:8000/docs).

## Your companies and filters

The project ships with starter files in `data/defaults/` (`companies.json`, `filters.json`).
To use your own, put a file with the same name in `data/user/`. If it's there, it is used
instead of the default. Otherwise the default is used.

Filters you add or delete on the Filters tab are saved to `data/user/filters.json`, so the
defaults are never changed. Delete a file from `data/user/` to go back to the default.
`data/user/` and the database are git-ignored.

## To do

- Add URL discovery so new companies can be added from the page
- Let companies be edited from the page like filters