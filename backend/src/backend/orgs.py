"""`uv run ats-mesh --orgs ...`: keep the company lists and the database in step."""

from backend import db
from backend.companies import add_missing_defaults, load_companies, remove_company
from backend.pipeline.view import remove_company_filters


def update() -> None:
    """Add missing companies to your list. Nothing is removed or pulled."""
    added = add_missing_defaults()
    for name in added:
        print(f"Added to data/user/companies.json: {name}")
    if not added:
        print("Your company list is already up to date.")

    # a company's ATS settings aren't in the database, so these can't be added back
    names = {c["name"] for c in load_companies()}
    saved = db.raw_counts()
    for name in sorted(saved.keys() - names, key=str.casefold):
        print(f"{name}: has {saved[name]} saved jobs but is not in companies.json")


def remove(name: str) -> None:
    wanted = name.casefold()
    saved = db.raw_counts()
    listed = [c["name"] for c in load_companies()]
    match = next((n for n in [*listed, *saved] if n.casefold() == wanted), None)
    if match is None:
        print(f"No company called {name!r}")
        return
    count = sum(n for company, n in saved.items() if company.casefold() == wanted)
    answer = input(f"Delete {match}, its filters and {count} saved jobs? [y/N] ")
    if answer.strip().lower() != "y":
        print("Nothing was deleted.")
        return
    remove_company(match)
    remove_company_filters(match)
    db.delete_company(match)
    print(f"Deleted {match}.")
