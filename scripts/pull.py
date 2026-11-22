"""Pull jobs from every company, store them, and apply the filters. Once, then exit.

    uv run --project backend python scripts/pull.py

Run it by hand or from cron / a systemd timer. The website's refresh button runs
the same backend.core.pipeline.run().
"""

from backend.core import pipeline

if __name__ == "__main__":
    pipeline.run()
