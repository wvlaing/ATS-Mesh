"""Work out which ATS a careers link runs on, and its companies.json settings.

The URL itself is checked first, then the page's HTML if that isn't enough.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

CONFIDENT_SCORE = 5  # a weight-5 signature is definitive on its own
HTTP_TIMEOUT = 15.0

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# ------------------------------------------------------------- signatures
# (regex, weight). 5 = definitive alone, 2 to 4 = corroborating.
# Named groups become access info: board_token, job_board, tenant, dc, site, host.
# Subdomain labels use {1,63} plus a lookbehind so scanning big HTML stays fast.

SIGNATURES: dict[str, list[tuple[str, int]]] = {
    "greenhouse": [
        (
            r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io/(?!embed)(?P<board_token>[\w-]+)",
            5,
        ),
        (r"greenhouse\.io/embed/job_board(?:/js)?\?for=(?P<board_token>[\w-]+)", 5),
        (r"boards-api\.greenhouse\.io/v1/boards/(?P<board_token>[\w-]+)", 5),
        (
            r"PUBLIC_GREENHOUSE_BOARD[\"']?\s*[:=]\s*[\"'](?P<board_token>[\w-]+)[\"']",
            5,
        ),
        (r"greenhouseId", 5),
        (r"[?&;]gh_jid=", 5),
        (r"\bGrnhse\b", 3),
        (r"greenhouse\.io", 2),
    ],
    "ashby": [
        (r"jobs\.ashbyhq\.com/(?P<job_board>[\w.%-]+)", 5),
        (r"api\.ashbyhq\.com/posting-api/job-board/(?P<job_board>[\w.%-]+)", 5),
        (r"cdn\.ashbyprd\.com", 5),
        (r"[?&;]ashby_jid=", 4),
        (r"ashbyhq\.com", 2),
    ],
    "lever": [
        (r"jobs(?:\.eu)?\.lever\.co/(?P<board_token>[\w-]+)", 5),
        (r"api(?:\.eu)?\.lever\.co/v0/postings/(?P<board_token>[\w-]+)", 5),
        (r"[?&;]lever-(?:source|via|origin)", 2),
    ],
    "phenom": [
        (r"phenompeople\.com", 5),
        (r"\bphApp\b", 3),
    ],
    "smartrecruiters": [
        (r"(?:jobs|careers)\.smartrecruiters\.com/(?P<board_token>[\w-]+)", 5),
        (r"api\.smartrecruiters\.com/v1/companies/(?P<board_token>[\w-]+)", 5),
        (r"smartrecruiters\.com", 4),
    ],
    "avature": [
        (r"avature\.portal", 5),
        (r"(?<![\w-])(?P<tenant>[\w-]{1,63})\.avature\.net", 5),
        (r"\bavature\b", 2),
    ],
    "workday": [
        (
            (
                r"(?<![\w-])(?P<tenant>[\w-]{1,63})\.(?P<dc>wd\d{1,3})\.myworkdayjobs\.com"
                r"(?:/(?:wday/cxs/[\w-]+/)?(?:[a-z]{2}-[A-Z]{2}/)?(?P<site>[\w-]+))?"
            ),
            5,
        ),
        (r"myworkdaysite\.com", 5),
        (r"/wday/cxs/", 3),
    ],
    "oracle": [
        (
            r"(?<![\w.-])(?P<host>[\w-]{1,63}\.fa\.(?:[\w-]{1,30}\.)?oraclecloud\.com)",
            5,
        ),
        (r"hcmUI/CandidateExperience/[\w-]+/sites/(?P<site>[\w-]+)", 5),
        (r"recruitingCEJobRequisitions", 5),
    ],
    # The careers page lives on the company's own domain, so app.jobvite.com
    # showing up in the HTML is only a flag. The portal is the careers page itself.
    "jobvite": [
        (r"app\.jobvite\.com", 5),
        (r"jobs\.jobvite\.com/(?P<board_token>[\w-]+)", 5),
        (r"[?&]__jv(?:sd|st)=", 4),  # Jobvite tracking params on posting URLs
        (r"jobvite\.com", 2),
    ],
    "icims": [(r"(?<![\w-])(?P<tenant>[\w-]{1,63})\.icims\.com", 5)],
    "taleo": [(r"(?<![\w-])(?P<tenant>[\w-]{1,63})\.taleo\.net", 5)],
    "successfactors": [
        (r"successfactors\.(?:com|eu)", 5),
        (r"jobs2web", 4),
    ],
    "workable": [(r"apply\.workable\.com/(?P<board_token>[\w-]+)", 5)],
    "recruitee": [(r"(?<![\w-])(?P<board_token>[\w-]{1,63})\.recruitee\.com", 5)],
    "bamboohr": [
        (r"(?<![\w-])(?P<board_token>[\w-]{1,63})\.bamboohr\.com/(?:careers|jobs)", 5)
    ],
    "teamtailor": [(r"(?<![\w-])(?P<board_token>[\w-]{1,63})\.teamtailor\.com", 5)],
    "eightfold": [(r"(?<![\w-])(?P<tenant>[\w-]{1,63})\.eightfold\.ai", 5)],
}

RULES = {
    ats: [(re.compile(pattern, re.IGNORECASE), weight) for pattern, weight in sigs]
    for ats, sigs in SIGNATURES.items()
}

# Generic subdomains that are never a company token.
IGNORED_TOKENS = {
    "www", "api", "cdn", "app", "apps", "static", "assets", "embed",
    "careers", "jobs", "boards", "job-boards",
}  # fmt: skip

LOCALE = re.compile(r"[a-z]{2}-[A-Z]{2}")


@dataclass
class Hit:
    ats: str
    score: int = 0
    access: dict[str, str] = field(default_factory=dict)


def score_sources(sources: list[str]) -> list[Hit]:
    """The ATSs the sources point to with confidence, best first. Each signature
    counts once."""
    hits = []
    for ats, rules in RULES.items():
        hit = Hit(ats)
        for rx, weight in rules:
            for text in sources:
                m = rx.search(text)
                if not m:
                    continue
                hit.score += weight
                for key, value in m.groupdict().items():
                    if value and value.lower() not in IGNORED_TOKENS:
                        hit.access.setdefault(key, value)
                break
        if hit.score >= CONFIDENT_SCORE:
            hits.append(hit)
    return sorted(hits, key=lambda h: h.score, reverse=True)


def phenom_portal(page_url: str) -> str:
    """https://careers.x.com/us/en/job/123 -> https://careers.x.com/us/en/search-results"""
    p = urlparse(page_url)
    parts = [s for s in p.path.split("/") if s][:2]
    prefix = "/" + "/".join(parts) if len(parts) == 2 else ""
    return f"{p.scheme}://{p.netloc}{prefix}/search-results"


def settings(hit: Hit, page_url: str) -> dict[str, str] | None:
    """The company's companies.json block, or None if a needed value wasn't found."""
    a = hit.access
    match hit.ats:
        case "greenhouse":
            entry = {"board_token": a.get("board_token")}
        case "ashby":
            entry = {"board_name": a.get("job_board")}
        case "lever":
            entry = {"client_name": a.get("board_token")}
        case "smartrecruiters":
            entry = {"company_identifier": a.get("board_token")}
        case "oracle":
            entry = {"host": a.get("host"), "site": a.get("site")}
        case "phenom":
            entry = {"portal": phenom_portal(page_url)}
        case "workday":
            tenant, dc, site = a.get("tenant"), a.get("dc"), a.get("site")
            if site and (LOCALE.fullmatch(site) or site == "wday"):
                site = None
            portal = None
            if tenant and dc and site:
                host = f"https://{tenant}.{dc}.myworkdayjobs.com"
                portal = f"{host}/wday/cxs/{tenant}/{site}/jobs"
            entry = {"portal": portal}
        case "jobvite" | "avature":  # the portal is the careers page, minus ?...
            entry = {
                "portal": urlparse(page_url)._replace(query="", fragment="").geturl()
            }
        case _:
            return None
    return entry if all(entry.values()) else None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def name_mismatch(company: str, hit: Hit) -> bool:
    """True if the board's token looks nothing like the company name."""
    tokens = [
        _slug(hit.access.get(k, "")) for k in ("board_token", "job_board", "tenant")
    ]
    tokens = [t for t in tokens if t]
    name = _slug(company)
    return bool(tokens) and not any(name in t or t in name for t in tokens)


def detect(url: str) -> tuple[list[Hit], str]:
    """(confident matches, the URL the page ended up at). Raises httpx.HTTPError
    if the page was needed and couldn't be loaded."""
    hits = score_sources([url])
    # the URL alone is enough only if it also gives us the settings
    if hits and settings(hits[0], url):
        return hits, url
    with httpx.Client(
        follow_redirects=True, timeout=HTTP_TIMEOUT, headers=HEADERS
    ) as client:
        resp = client.get(url)
    page_url = str(resp.url)
    redirects = [str(r.url) for r in resp.history]
    return score_sources([url, *redirects, page_url, resp.text]), page_url
