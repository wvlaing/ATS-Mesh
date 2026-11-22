# ATS Mesh

Pulls open roles from many company career sites into one filtered list.
The backend is a FastAPI app; with the server running, its API docs are at http://127.0.0.1:8000/docs.

```
backend/    Python (uv). Adapters, filters, the database code, and the API the page talks to
frontend/   React + Vite + TypeScript. The page itself
scripts/    Entry points you run: pull, serve, export to Excel
data/       Yours, not code: companies.json, filters.json, jobs.db
```

`data/companies.json`, `data/filters.json` and the database are git-ignored. On first
run, the files in `data/examples/` are copied into place.

The scripts and the website are two doors into the same code: `scripts/pull.py` and the
page's refresh button both call `backend.core.pipeline.run()`.

## Run it

Set up once:

```
cd backend && uv sync
cd ../frontend && npm install
```

Then, from the project root, two terminals while working on the page:

```
uv run --project backend python scripts/serve.py    # API on http://127.0.0.1:8000
cd frontend && npm run dev                          # page on http://localhost:5173 (proxies /api)
```

Or build the page once and let the backend serve everything:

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

- add url in ui
