# ATS Mesh

Pulls job listings from several company career sites, with the ability to filter out job titles

The backend is Python, used for collecting all of the job listings and orchestrating the database with the UI built with React.

While the server is running, API docs are at http://127.0.0.1:8000/docs.

```
backend/    Python (uv). Adapters, filters, the database code, and the API the page talks to
frontend/   React + Vite + TypeScript. The page itself
scripts/    Entry points you run: pull, serve, export to Excel
data/       defaults/ (companies.json, filters.json), user/ (your own copies), jobs.db
```

The scripts and the website are two doors into the same code: `scripts/pull.py` and the
page's refresh button both call `backend.core.pipeline.run()`.

## Your companies and filters

`data/defaults/` holds the companies and filters that ship with the project. To use your own,
put a `companies.json` and/or `filters.json` in `data/user/` (git-ignored). If a file is in
`data/user/` it is used instead of the default; otherwise the default is. Filters you add or
delete on the Filters tab are saved to `data/user/filters.json`, so the defaults stay untouched.
Delete a file from `data/user/` to go back to the default.

## Database

SQLite is the default and needs no setup (`data/jobs.db`). To use Postgres instead, set
`ATS_MESH_DB` before running anything:

```
export ATS_MESH_DB=postgresql://user:password@localhost/atsmesh   # Postgres (the database must exist)
export ATS_MESH_DB=sqlite:///data/other.db                        # a different SQLite file
```

The tables are created on first run. Unset it to go back to SQLite.

## Run it

Set up once (`uv sync` creates `backend/.venv`, `npm install` creates `frontend/node_modules`; neither is checked in):

```
cd backend && uv sync
cd ../frontend && npm install
```

Then, from the project root, two terminals while working on the page:

```
uv run --project backend python scripts/serve.py    # API on http://127.0.0.1:8000
cd frontend && npm run dev                          # page on http://localhost:5173 (proxies /api)
```

Or build the page once and let the backend serve everything. On a server, add
`--host 0.0.0.0 --no-browser` (or set `ATS_MESH_HOST`) so it's reachable from other machines:

```
cd frontend && npm run build
cd .. && uv run --project backend python scripts/serve.py    # page + API on :8000
```

Other scripts, same way (from the project root):

```
uv run --project backend python scripts/pull.py          # pull and filter once, no website
uv run --project backend python scripts/export_xlsx.py   # write jobs.xlsx to the Desktop
```

## To do

- Add URL discovery so that new companies can be added in through the UI
- Find an alterative way to handle compnaies and filters under the hood