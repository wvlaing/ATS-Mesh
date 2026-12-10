"""Pull one company and print what happened. Nothing is saved to the database.

uv run python scripts/test_company.py McKinsey
uv run python scripts/test_company.py McKinsey --txt    also write Desktop/McKinsey.txt
uv run python scripts/test_company.py Deloitte --pages 3    first 3 pages (Deloitte only)
"""

import argparse
import asyncio
import sys
import traceback
from pathlib import Path
from typing import TextIO

import httpx
from backend.adapters import ADAPTERS
from backend.companies import load_companies
from backend.models import Company, RawJob
from backend.pipeline import clean
from backend.pipeline.pull import HEADERS
from backend.pipeline.view import load_filters, passes

SHOWN = 20  # jobs listed in the terminal; the text file gets them all

report: TextIO | None = None  # the text file, written as we go
last: httpx.Response | None = None


def say(text: str = "", terminal: bool = True) -> None:
    if report:
        print(text, file=report, flush=True)
    if terminal:
        print(text, flush=True)


async def on_response(response: httpx.Response) -> None:
    global last
    await response.aread()
    last = response
    request = response.request
    say(f"{request.method} {response.status_code} {request.url}")


async def fetch(company: Company) -> list[RawJob]:
    async with httpx.AsyncClient(
        headers=HEADERS,
        timeout=30,
        follow_redirects=True,
        event_hooks={"response": [on_response]},
    ) as client:
        return await ADAPTERS[company["ats"]](company).fetch_jobs(client, set())


def show_last_response() -> None:
    if last is None:
        say("\nThe site never answered.")
        return
    say(f"\nLast response: {last.status_code} {last.url}")
    say(f"headers: {dict(last.headers)}", terminal=False)
    print(last.text[:600])
    if report:
        report.write(last.text[:300_000] + "\n")


def run(company: Company) -> None:
    say(f"{company['name']} ({company['ats']}) {company['access']}\n")
    try:
        jobs = asyncio.run(fetch(company))
    except Exception:
        say("\nFAILED")
        say(traceback.format_exc())
        show_last_response()
        return

    filters = load_filters()
    cleaned = [c for job in jobs if (c := clean.clean_job(job))]
    kept = [c for c in cleaned if passes(c, filters.for_company(company["name"]))]
    say(f"\n{len(jobs)} read, {len(cleaned)} after cleanup, {len(kept)} after filters")
    if not jobs:
        show_last_response()
    for number, job in enumerate(jobs):
        line = f"{job.title} | {'; '.join(job.locations[:5])} | {job.url}"
        say(line, terminal=number < SHOWN)
    if len(jobs) > SHOWN:
        print(f"... {len(jobs) - SHOWN} more (use --txt to see them all)")


def main() -> None:
    global report
    parser = argparse.ArgumentParser()
    parser.add_argument("company", help="the name as it is in companies.json")
    parser.add_argument("--txt", action="store_true", help="also save to the Desktop")
    parser.add_argument("--pages", type=int, help="stop after this many (Deloitte)")
    args = parser.parse_args()

    wanted = args.company.casefold()
    company = next(
        (c for c in load_companies() if c["name"].casefold() == wanted), None
    )
    if company is None:
        sys.exit(f"No company called {args.company!r} in companies.json")
    if company["ats"] not in ADAPTERS:
        sys.exit(f"There is no adapter called {company['ats']!r}")

    if args.pages:
        company["access"]["max_pages"] = args.pages
    if args.txt:
        path = Path.home() / "Desktop" / f"{company['name']}.txt"
        path.parent.mkdir(exist_ok=True)
        report = path.open("w", encoding="utf-8")
        print(f"Writing to {path}")
    try:
        run(company)
    except KeyboardInterrupt:
        say("\nStopped")


if __name__ == "__main__":
    main()
