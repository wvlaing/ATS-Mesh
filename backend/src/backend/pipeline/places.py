"""All the location cleanup lives here, and it runs in the cleanup step (clean.py).


    Location normalization is all done here. It runs when clean_jobs is built, so nothing after that deals with messy names.

    normalize_locations("Austin, TX; boston, us; Hybrid - San Jose, CALIFORNIA", title)
    -> places    ["Austin, TX, United States", "Boston, MA, United States", "San Jose, CA, United States"]
       work_mode "Hybrid"        ("Onsite" / "Remote" / "Hybrid" / "")
       review    True if something couldn't be pinned down

The rest of the program only ever sees clean places, so "is it in the US?" is just
is_non_us(). Everything you'd edit is in the lists at the top: STATES, US_CITIES,
COUNTRIES, FOREIGN_CITIES, REGIONS, JUNK, and OVERRIDES for one-offs.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import get_close_matches
from functools import cache
from typing import NamedTuple

US = "United States"
NYC = "New York (NYC)"
REMOTE_US = "Remote - United States"
MULTIPLE = "Multiple Locations"
FILL_STATE_FROM_CITY = (
    True  # "Boston, us" -> "Boston, MA, United States" (False: "Boston, United States")
)


# ONE-OFF FIXES. Key = the messy string (case/spacing ignored). Value = exactly
# what you want out, ";" for several. "" drops it. Checked against the whole raw
# value first, then each ";" piece (with Remote/Hybrid/Onsite words removed).

OVERRIDES = {
    "Arlington, 1201 Wilson, Corp": "Arlington, VA, United States",
    "Arlington": "Arlington, VA, United States",
    "Birmingham": "Birmingham, AL, United States",
    "Pleasanton": "Pleasanton, CA, United States",
    "Waltham": "Waltham, MA, United States",
    "Oakland": "Oakland, CA, United States",
    "SoCal": "Southern California, CA, United States",
    "Poland OR Romania": "Poland; Romania",
    "Paris, TX": "Paris, TX, United States",
    "Athens, GA": "Athens, GA, United States",
    "Dublin": "Dublin, Ireland",  # bare Dublin; "Dublin, CA" still works
    "Remote - Ontario OR British Columbia": "Ontario, Canada; British Columbia, Canada",
    # store/mall names that showed up as locations
    "Barton Creek, United States": "Austin, TX, United States",
    "Domain Northside, United States": "Austin, TX, United States",
    "Baybrook, United States": "Houston, TX, United States",
    "Galleria Dallas, United States": "Dallas, TX, United States",
    "La Cantera, United States": "San Antonio, TX, United States",
    "North Star, United States": "San Antonio, TX, United States",
}

# --------------------------------------------------------------------------- #
# DATA
# --------------------------------------------------------------------------- #
STATES = """AL Alabama; AK Alaska; AZ Arizona; AR Arkansas; CA California; CO Colorado; CT Connecticut;
DE Delaware; DC District of Columbia; FL Florida; GA Georgia; HI Hawaii; ID Idaho; IL Illinois; IN Indiana;
IA Iowa; KS Kansas; KY Kentucky; LA Louisiana; ME Maine; MD Maryland; MA Massachusetts; MI Michigan;
MN Minnesota; MS Mississippi; MO Missouri; MT Montana; NE Nebraska; NV Nevada; NH New Hampshire;
NJ New Jersey; NM New Mexico; NY New York; NC North Carolina; ND North Dakota; OH Ohio; OK Oklahoma;
OR Oregon; PA Pennsylvania; RI Rhode Island; SC South Carolina; SD South Dakota; TN Tennessee; TX Texas;
UT Utah; VT Vermont; VA Virginia; WA Washington; WV West Virginia; WI Wisconsin; WY Wyoming;
PR Puerto Rico; GU Guam; VI Virgin Islands"""

# "City, ST; City, ST". Big/common US cities (add freely). A city used by two states
# (Birmingham, Portland, Columbia, Clayton...) is deliberately NOT here; give those a state
# in the data or add a line in OVERRIDES.
US_CITIES = """
Abilene TX; Acton MA; Addison TX; Akron OH; Albany NY; Albuquerque NM; Allen TX; Allentown PA; Alpharetta GA;
Anchorage AK; Ann Arbor MI; Annapolis Junction MD; Appleton WI; Arvada CO; Ashburn VA; Atlanta GA; Austin TX;
Bakersfield CA; Baltimore MD; Baton Rouge LA; Bay Area CA; Bedford MA; Bellevue WA; Belton MO; Bend OR;
Bentonville AR; Bismarck ND; Boca Raton FL; Boise ID; Boston MA; Boulder CO; Boxborough MA; Boynton Beach FL;
Brook Park OH; Brooklyn NY; Broomfield CO; Buffalo NY; Burlington MA; Cambridge MA; Carlsbad CA; Carrollton TX;
Carson City NV; Cary NC; Centennial CO; Chandler AZ; Chantilly VA; Charleston WV; Charlotte NC;
Charlottesville VA; Chattanooga TN; Cheyenne WY; Chicago IL; Cincinnati OH; Cleveland OH; Colorado Springs CO;
Columbus OH; Concord NH; Coral Gables FL; Costa Mesa CA; Cottonwoods UT; Crystal City VA; Dallas TX; Dayton OH;
Denver CO; Des Moines IA; Detroit MI; Dover DE; Duluth GA; Durham NC; East Bay CA; El Paso TX;
El Segundo CA; Foster City CA; Fort Collins CO; Fort Lauderdale FL; Fort Myers FL; Fort Worth TX; Frankfort KY;
Fremont CA; Fresno CA; Frisco TX; Fulton MD; Glendale CA; Goodyear AZ; Grand Rapids MI; Grandview Heights OH;
Grapevine TX; Greenville SC; Greenwood Village CO; Harrisburg PA; Hartford CT; Helena MT; Herndon VA;
Herriman UT; Highlands Ranch CO; Hillsboro OR; Hoboken NJ; Hollywood FL; Holmdel NJ; Honolulu HI; Houston TX;
Huntsville AL; Independence MO; Indianapolis IN; Irvine CA; Irving TX; Iselin NJ; Jackson MS; Jacksonville FL;
Jamaica NY; Jericho NY; Jersey City NJ; Juneau AK; Kansas City MO; Katy TX; Kirkland WA; Knoxville TN;
Las Vegas NV; Leawood KS; Lincoln NE; Little Rock AR; Littleton CO; Long Island City NY; Los Altos CA;
Los Angeles CA; Louisville KY; Madison WI; Maitland FL; Malvern PA; Maynard MA; McKinney TX; McLean VA;
Melbourne FL; Melville NY; Memphis TN; Menlo Park CA; Miami FL; Milpitas CA; Milwaukee WI; Minneapolis MN;
Montpelier VT; Montvale NJ; Morristown NJ; Mount Juliet TN; Mountain View CA; Nashua NH; Nashville TN;
New Brunswick NJ; New Orleans LA; Newark NJ; Novato CA; O'Fallon MO; Ocala FL; Oklahoma City OK; Omaha NE;
Orange County CA; Orlando FL; Overland Park KS; Palo Alto CA; Philadelphia PA; Phoenix AZ; Pierre SD;
Pittsburgh PA; Plano TX; Plantation FL; Plymouth MA; Providence RI; Purchase NY; Raleigh NC;
Rancho Cordova CA; Red Oak TX; Redmond WA; Redwood City CA; Reno NV; Research Triangle Park NC; Reston VA;
Richardson TX; Richmond VA; Riverside CA; Rochester NY; Rockville MD; Rogers AR; Roseville CA; Sacramento CA;
Salt Lake City UT; San Antonio TX; San Bruno CA; San Diego CA; San Francisco CA; San Jose CA; San Mateo CA;
San Ramon CA; Sandy UT; Santa Clara CA; Santa Fe NM; Santa Monica CA; Scottsdale AZ; Seattle WA; Secaucus NJ;
Shreveport LA; Silicon Valley CA; Silver Spring MD; South San Francisco CA; Southfield MI; Springfield MO;
St. Louis MO; St. Paul MN; St. Petersburg FL; Stamford CT; Sunnyvale CA; Sunrise FL; Suwanee GA; Syracuse NY;
Tallahassee FL; Tampa FL; Tempe AZ; Toledo OH; Topeka KS; Trenton NJ; Tucson AZ; Tulsa OK; Union City CA;
Vienna VA; Virginia Beach VA; Walnut Creek CA; Wellington FL; West Des Moines IA; West Jordan UT;
West Palm Beach FL; Westlake Village CA; White Plains NY; Wichita KS; Wilkes-Barre PA; Winston-Salem NC;
Oakland CA; Waltham MA; Pleasanton CA; Armonk NY; Bethesda MD; Poughkeepsie NY;
Hopewell Junction NY; Yorktown Heights NY; Beaverton OR
"""

# Nicknames / abbreviations -> a name from US_CITIES above.
CITY_ALIASES = {
    "sf": "San Francisco",
    "san fran": "San Francisco",
    "chi": "Chicago",
    "sea": "Seattle",
    "atl": "Atlanta",
    "bos": "Boston",
    "silicon valley": "San Jose",
    "bay area": "San Francisco",
    "san francisco bay area": "San Francisco",
    "sac": "Sacramento",
    "okc": "Oklahoma City",
    "slc": "Salt Lake City",
    "philly": "Philadelphia",
    "dfw": "Dallas",
}

# A "city" with these keys is New York (NYC), with or without a state.
NYC_KEYS = {"new york", "new york city", "nyc", "ny city"}

# country -> every way it shows up ("|" separated; dots/spaces/case ignored).
# Codes of 3 letters or fewer must be written in CAPITALS in the data to count (so "in"/"can" aren't misread).
COUNTRIES = {
    US: "us|usa|u.s.|u.s.a.|united states|united states of america|the united states|america",
    "Canada": "canada|CAN",
    "United Kingdom": "uk|GB|GBR|united kingdom|great britain|england|scotland|wales|northern ireland",
    "Ireland": "ireland|IE|IRL",
    "Mexico": "mexico|MX|MEX",
    "India": "india|IND|maharashtra|uttar pradesh|telangana|karnataka|tamil nadu|haryana|gujarat|"
    "west bengal|kerala|andhra pradesh|rajasthan|madhya pradesh",
    "China": "china|CN|CHN",
    "Japan": "japan|JP|JPN",
    "Australia": "australia|AU|AUS",
    "New Zealand": "new zealand|NZ|NZL",
    "Germany": "germany|DEU",
    "France": "france|FR|FRA",
    "Spain": "spain|ESP",
    "Italy": "italy|ITA",
    "Netherlands": "netherlands|the netherlands|NL|NLD",
    "Belgium": "belgium|BEL",
    "Switzerland": "switzerland|CHE",
    "Austria": "austria|AUT",
    "Sweden": "sweden|SWE",
    "Norway": "norway|NOR",
    "Denmark": "denmark|DNK",
    "Finland": "finland|FIN",
    "Poland": "poland|PL|POL",
    "Portugal": "portugal|PRT",
    "Greece": "greece",
    "Czechia": "czechia|czech republic|CZE",
    "Hungary": "hungary|HUN",
    "Romania": "romania|ROU",
    "Bulgaria": "bulgaria",
    "Croatia": "croatia|HRV",
    "Serbia": "serbia",
    "Ukraine": "ukraine",
    "Türkiye": "turkey|türkiye|turkiye|TUR",
    "Israel": "israel|ISR",
    "United Arab Emirates": "UAE|ARE|united arab emirates",
    "Saudi Arabia": "saudi arabia|SAU|KSA",
    "Qatar": "qatar",
    "Egypt": "egypt",
    "Jordan": "jordan|JOR",
    "South Africa": "south africa|ZAF",
    "Nigeria": "nigeria",
    "Kenya": "kenya",
    "Ghana": "ghana",
    "Singapore": "singapore|singapur|SG|SGP",
    "Malaysia": "malaysia|MY|MYS",
    "Indonesia": "indonesia|IDN",
    "Philippines": "philippines|PHL",
    "Thailand": "thailand|THA",
    "Vietnam": "vietnam|VNM",
    "South Korea": "south korea|korea|KR|KOR",
    "Taiwan": "taiwan|TWN",
    "Hong Kong": "hong kong|HK|HKG",
    "Pakistan": "pakistan",
    "Bangladesh": "bangladesh",
    "Sri Lanka": "sri lanka",
    "Brazil": "brazil|BR|BRA",
    "Argentina": "argentina|ARG",
    "Chile": "chile|CHL",
    "Colombia": "colombia|COL",
    "Peru": "peru",
    "Costa Rica": "costa rica|CRI",
    "Panama": "panama",
    "Uruguay": "uruguay",
    "Dominican Republic": "dominican republic",
    "Guatemala": "guatemala",
    "Ecuador": "ecuador",
    "Morocco": "morocco",
    "Tunisia": "tunisia",
    "Algeria": "algeria",
    "Ethiopia": "ethiopia",
    "Tanzania": "tanzania",
    "Uganda": "uganda",
    "Rwanda": "rwanda",
    "Senegal": "senegal",
    "Côte d'Ivoire": "cote d'ivoire|côte d'ivoire|ivory coast",
    "Democratic Republic of the Congo": "democratic republic of congo|democratic republic of the congo|congo",
    "Estonia": "estonia",
    "Latvia": "latvia",
    "Lithuania": "lithuania",
    "Slovakia": "slovakia",
    "Slovenia": "slovenia",
    "Luxembourg": "luxembourg",
    "Iceland": "iceland",
    "Malta": "malta",
    "Cyprus": "cyprus",
    "Albania": "albania",
    "Bosnia and Herzegovina": "bosnia|bosnia and herzegovina",
    "Armenia": "armenia",
    "Kazakhstan": "kazakhstan",
    "Uzbekistan": "uzbekistan",
    "Mongolia": "mongolia",
    "Cambodia": "cambodia",
    "Afghanistan": "afghanistan",
    "Lebanon": "lebanon",
    "Kuwait": "kuwait",
    "Bahrain": "bahrain",
    "Bolivia": "bolivia",
    "Venezuela": "venezuela",
    "El Salvador": "el salvador",
    "Trinidad and Tobago": "trinidad|trinidad and tobago",
    "Bahamas": "bahamas",
}

# "XX-Country-City" style prefixes ("IL-Israel-Remote", "DE-Munich-MSO"): two-letter code -> country.
# Only used when the next piece is a country or a known foreign city, so "CA-San Francisco" stays California.
ISO2 = {
    "AU": "Australia",
    "GB": "United Kingdom",
    "IN": "India",
    "MX": "Mexico",
    "DE": "Germany",
    "FR": "France",
    "SE": "Sweden",
    "BR": "Brazil",
    "NZ": "New Zealand",
    "IL": "Israel",
    "JP": "Japan",
    "PL": "Poland",
    "CH": "Switzerland",
    "NL": "Netherlands",
    "KR": "South Korea",
    "SG": "Singapore",
    "MY": "Malaysia",
    "FI": "Finland",
    "DK": "Denmark",
    "IE": "Ireland",
    "IT": "Italy",
    "NO": "Norway",
    "BE": "Belgium",
    "CA": "Canada",
    "ES": "Spain",
    "CN": "China",
    "AT": "Austria",
    "PT": "Portugal",
    "HK": "Hong Kong",
    "AR": "Argentina",
    "CO": "Colombia",
    "ID": "Indonesia",
}

# Big non-US cities (for strings with no country). "City = Country; ..."
FOREIGN_CITIES = """
London = United Kingdom; Edinburgh = United Kingdom; Glasgow = United Kingdom;
Belfast = United Kingdom; Paris = France; Lyon = France; Berlin = Germany;
Munich = Germany; Hamburg = Germany; Frankfurt = Germany; Düsseldorf = Germany; Cologne = Germany;
Amsterdam = Netherlands; Brussels = Belgium; Madrid = Spain; Barcelona = Spain; Lisbon = Portugal;
Rome = Italy; Milan = Italy; Zurich = Switzerland; Geneva = Switzerland; 
Prague = Czechia; Warsaw = Poland; Krakow = Poland; Budapest = Hungary; Bucharest = Romania;
Stockholm = Sweden; Copenhagen = Denmark; Oslo = Norway; Helsinki = Finland; Athens = Greece;
Istanbul = Türkiye; Tel Aviv = Israel; Dubai = United Arab Emirates; Abu Dhabi = United Arab Emirates;
Tbilisi = Georgia; Riyadh = Saudi Arabia; Cairo = Egypt; Lagos = Nigeria; Nairobi = Kenya; Cape Town = South Africa;
Johannesburg = South Africa; Mumbai = India; Bangalore = India; Bengaluru = India; Hyderabad = India;
Pune = India; Chennai = India; Delhi = India; New Delhi = India; Gurgaon = India; Gurugram = India;
Noida = India; Kolkata = India; Singapore = Singapore; Kuala Lumpur = Malaysia; Jakarta = Indonesia;
Manila = Philippines; Bangkok = Thailand; Hanoi = Vietnam; Ho Chi Minh City = Vietnam; Tokyo = Japan;
Osaka = Japan; Seoul = South Korea; Beijing = China; Shanghai = China; Shenzhen = China; Taipei = Taiwan;
Sydney = Australia; Brisbane = Australia; Perth = Australia;
Canberra = Australia; Auckland = New Zealand; Toronto = Canada;
Vancouver = Canada; Montreal = Canada; Montréal = Canada; Ottawa = Canada; Calgary = Canada;
Edmonton = Canada; Waterloo = Canada; Mississauga = Canada; Mexico City = Mexico; Guadalajara = Mexico;
Monterrey = Mexico; Sao Paulo = Brazil; São Paulo = Brazil; Rio de Janeiro = Brazil;
Buenos Aires = Argentina; Santiago = Chile; Bogota = Colombia; Bogotá = Colombia; Lima = Peru;
Rotterdam = Netherlands; Porto = Portugal; Bern = Switzerland; Wroclaw = Poland; Gdansk = Poland;
Cluj = Romania; Sofia = Bulgaria; Gothenburg = Sweden; Malmö = Sweden; Aarhus = Denmark; Tallinn = Estonia;
Riga = Latvia; Vilnius = Lithuania; Kyiv = Ukraine; Belgrade = Serbia; Zagreb = Croatia; Brno = Czechia;
Dusseldorf = Germany; Stuttgart = Germany; Leipzig = Germany; Nuremberg = Germany; Nürnberg = Germany;
Munchen = Germany; München = Germany; Wien = Austria; Praha = Czechia; Kraków = Poland; Warszawa = Poland;
Zürich = Switzerland; Reykjavik = Iceland; Reykjavík = Iceland; Solna = Sweden; Soborg = Denmark; Lysaker = Norway;
Zaventem = Belgium; Brussel = Belgium; Espoo = Finland; Novi Sad = Serbia; Lucerne = Switzerland; Cork = Ireland;
Cardiff = United Kingdom; Leeds = United Kingdom; Sheffield = United Kingdom; Basingstoke = United Kingdom;
Staines = United Kingdom; Egham = United Kingdom; Surrey = United Kingdom;
Jerusalem = Israel; Herzliya = Israel; Petah Tikva = Israel; Ramat-Gan = Israel; Beirut = Lebanon;
Doha = Qatar; Amman = Jordan; Casablanca = Morocco; Accra = Ghana; Addis Ababa = Ethiopia; Abidjan = Côte d'Ivoire;
Kinshasa = Democratic Republic of the Congo; Colombo = Sri Lanka; Karachi = Pakistan; Islamabad = Pakistan;
Lahore = Pakistan; Rawalpindi = Pakistan; Peshawar = Pakistan; Faisalabad = Pakistan; Dhaka = Bangladesh;
Almaty = Kazakhstan; Tashkent = Uzbekistan; Ulaanbaatar = Mongolia; Ahmedabad = India; Mohali = India;
Vadodara = India; Navi Mumbai = India; Penang = Malaysia; Hsinchu = Taiwan; Causeway Bay = Hong Kong;
Wanchai = Hong Kong; Makati = Philippines; Pasay = Philippines; Nagoya = Japan; Fukuoka = Japan;
Yokohama = Japan; Chiyoda = Japan; Medellin = Colombia; Santo Domingo = Dominican Republic;
Guatemala City = Guatemala; Heredia = Costa Rica; Escazu = Costa Rica; CDMX = Mexico; Sao Jose dos Campos = Brazil
"""

# Region words -> output string (not a country; shown as-is)
REGIONS = {
    "northeast": "Northeast, United States",
    "southeast": "Southeast, United States",
    "southwest": "Southwest, United States",
    "midwest": "Midwest, United States",
    "west coast": "West Coast, United States",
    "east coast": "East Coast, United States",
    "national": US,
    "nationwide": US,
    "namer": "North America",
    "north america": "North America",
    "amer": "Americas",
    "americas": "Americas",
    "emea": "EMEA",
    "europe middle east africa": "EMEA",
    "new england": "New England, United States",
    "apac": "APAC",
    "latam": "LATAM",
    "europe": "Europe",
    "asia": "Asia",
}

CA_PROVINCES = (
    "ON Ontario; BC British Columbia; QC Quebec; AB Alberta; NS Nova Scotia; NB New Brunswick; "
    "MB Manitoba; SK Saskatchewan; NL Newfoundland and Labrador; PE Prince Edward Island"
)

# Tokens that mean nothing (dropped). Lowercase.
JUNK = {
    "n/a",
    "na",
    "none",
    "ukd",
    "usca",
    "job requisition - national only",
    "tbd",
    "location",
    "locations",
    "various",
    "update location",
    "job requisition",
    "national only",
    "only",
    "hq",
    "us only",
    "headquarters",
}

# Words that mark a chunk as an address/building, not a city.
ADDRESS_WORDS = {
    "street",
    "st",
    "ave",
    "avenue",
    "blvd",
    "boulevard",
    "rd",
    "road",
    "dr",
    "drive",
    "ln",
    "lane",
    "pkwy",
    "parkway",
    "hwy",
    "highway",
    "suite",
    "ste",
    "bldg",
    "bld",
    "building",
    "floor",
    "tower",
    "campus",
    "plaza",
    "square",
    "corp",
    "ops",
    "hq",
    "office",
    "headquarters",
    "practice",
    "mall",
    "center",
    "way",
}

# "2 Locations", "Multiple Cities": no place, but not junk either
_GENERIC = re.compile(
    r"\d+\s+locations?|multiple\s+(?:cities|locations)|locations?\s+negotiable", re.I
)

# Work-mode words (matched anywhere, in location or title)
MODE_PATTERNS = {
    "Remote": r"\bremote(?:ly)?\b(?!\s+(?:sensing|monitoring|control|access|desktop|server|diagnostics))"
    r"|\bwork(?:ing)?[\s-]*from[\s-]*(?:home|anywhere)\b|\bwfh\b|\btele[\s-]?(?:work|commut\w*)\b"
    r"|\bhome[\s-]?based\b|\banywhere\b",
    "Hybrid": r"\bhybrid\b",
    "Onsite": r"\bon[\s-]?site\b|\bin[\s-]?office\b|\bin[\s-]?person\b|\boffice[\s-]?based\b",
}
_MODE_RE = {m: re.compile(p, re.I) for m, p in MODE_PATTERNS.items()}
_ANY_MODE_RE = re.compile("|".join(MODE_PATTERNS.values()), re.I)
# fmt: on


# --------------------------------------------------------------------------- #
# LOOKUP TABLES (built from the data above)
# --------------------------------------------------------------------------- #
def _key(s: str) -> str:
    """lowercase, no dots, hyphens->space, saint/ft/mt unified, single spaces."""
    s = s.lower().replace(".", "").replace("-", " ").replace("_", " ")
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\bft\b", "fort", s)
    s = re.sub(r"\bmt\b", "mount", s)
    return re.sub(r"\s+", " ", s).strip()


def _letters(s: str) -> str:
    return re.sub(r"[^a-zà-ÿ]", "", s.lower())


CODE_TO_NAME = {
    c: n
    for c, n in (
        x.strip().split(" ", 1)
        for x in STATES.replace("\n", " ").split(";")
        if x.strip()
    )
}
STATE_NAME_TO_CODE = {_key(n): c for c, n in CODE_TO_NAME.items()}
CA_CODES = {c: n for c, n in (x.strip().split(" ", 1) for x in CA_PROVINCES.split(";"))}
CA_NAME_TO_CODE = {_key(n): c for c, n in CA_CODES.items()}

# city key -> (display name, state)
CITY = {}
for _item in US_CITIES.replace("\n", " ").split(";"):
    _item = _item.strip()
    if _item:
        _name, _st = _item.rsplit(" ", 1)
        CITY[_key(_name)] = (_name, _st)
for _alias, _target in CITY_ALIASES.items():
    CITY[_key(_alias)] = CITY[_key(_target)]
_HYPHEN_NAMES = [n for n, _ in CITY.values() if "-" in n]

FOREIGN = {}  # city key -> (display, country)
for _item in FOREIGN_CITIES.replace("\n", " ").split(";"):
    if "=" in _item:
        _n, _c = (p.strip() for p in _item.split("="))
        FOREIGN[_key(_n)] = (_n, _c)

COUNTRY = {}  # letters-only alias -> country
for _name, _aliases in COUNTRIES.items():
    for _a in _aliases.split("|"):
        COUNTRY[_letters(_a)] = _name
_CODES = {
    _letters(a)
    for al in COUNTRIES.values()
    for a in al.split("|")
    if a.isupper() and len(a) <= 3
}

# Washington DC (the bare word "Washington" stays the state)
CITY["washington dc"] = ("Washington", "DC")
CITY["dc metro"] = CITY["washington dc"]
CITY_STATE = {name: st for name, st in CITY.values()}
FOREIGN["tor"] = FOREIGN["toronto"]
CITY_KEYS = list(CITY)

_COUNTRY_TAIL = re.compile(
    r"^(.*\S)\s+(united\s+states(?:\s+of\s+america)?|u\.?\s?s\.?(?:\s?a\.?)?)$", re.I
)


# --------------------------------------------------------------------------- #
# TOKEN CLASSIFIER
# --------------------------------------------------------------------------- #
def _country(tok: str) -> str | None:
    letters = _letters(tok)
    if letters in _CODES and not tok.isupper():
        return None
    return COUNTRY.get(letters)


def _state(tok: str) -> str | None:
    """-> state code, or None. Case-insensitive on names; 2-letter codes must not be all lowercase."""
    if len(tok) == 2 and tok.upper() in CODE_TO_NAME and not tok.islower():
        return tok.upper()
    k = _key(tok)
    if k in STATE_NAME_TO_CODE:
        return STATE_NAME_TO_CODE[k]
    if k in ("dc", "washington dc"):
        return "DC"
    if len(k) >= 6 and (
        m := get_close_matches(k, STATE_NAME_TO_CODE, n=1, cutoff=0.86)
    ):  # "Pennysylvania"
        return STATE_NAME_TO_CODE[m[0]]
    return None


def _province(tok: str) -> str | None:
    if len(tok) == 2 and tok.isupper() and tok in CA_CODES:
        return tok
    return CA_NAME_TO_CODE.get(_key(tok))


def _is_addressy(tok: str) -> bool:
    words = [w.strip(".,").lower() for w in tok.split()]
    if any(ch.isdigit() for ch in tok) or "#" in tok:
        return True
    if any(len(w) == 1 for w in words):  # "Promontory A"
        return True
    return any(
        w in ADDRESS_WORDS for i, w in enumerate(words) if not (w == "st" and i == 0)
    )


def _known_city_prefix(k: str) -> str | None:
    words = k.split()
    for n in range(len(words), 0, -1):
        cand = " ".join(words[:n])
        if cand in CITY or cand in NYC_KEYS or cand in FOREIGN:
            return cand
    return None


def _pretty(tok: str) -> str:
    tok = re.sub(r"\s+", " ", tok).strip(" .,-")
    return tok.title() if tok.isupper() or tok.islower() else tok


def classify(tok: str, depth: int = 0) -> list[tuple[str, str]]:
    """One token -> list of (kind, value). kinds: city, state, country, province, region, unknown."""
    tok = tok.strip(" .,-")
    if not tok:
        return []
    low = tok.lower()
    if low in JUNK:
        return []
    k = _key(tok)
    if k in REGIONS:
        return [("region", REGIONS[k])]
    if c := _country(tok):
        return [("country", c)]
    # "X United States" glued together
    if (m := _COUNTRY_TAIL.match(tok)) and depth < 3:
        return [*classify(m.group(1), depth + 1), ("country", US)]
    if k in NYC_KEYS:
        return [("city", NYC)]
    if k in CITY:
        return [("city", CITY[k][0])]
    if k in FOREIGN:
        return [("foreign", k)]
    if s := _state(tok):
        return [("state", s)]
    if p := _province(tok):
        return [("province", p)]
    if depth < 3:
        # "CO Broomfield" / "MA Boston"
        if (m := re.match(r"^([A-Z]{2})\s+(.+)$", tok)) and m.group(1) in CODE_TO_NAME:
            return [("state", m.group(1)), *classify(m.group(2), depth + 1)]
        # "San Jose CA" / "Atlanta Georgia"
        m = re.match(r"^(.+?)\s+([A-Z]{2})$", tok)
        if m and m.group(2) in CODE_TO_NAME and not _is_addressy(m.group(1)):
            return [*classify(m.group(1), depth + 1), ("state", m.group(2))]
        words = tok.split()
        for n in (3, 2, 1):
            if len(words) > n and (
                s := STATE_NAME_TO_CODE.get(_key(" ".join(words[-n:])))
            ):
                return [*classify(" ".join(words[:-n]), depth + 1), ("state", s)]
    # city name inside an address-looking chunk ("San Jose Innovation Drive", "Houston 4")
    if p := _known_city_prefix(k):
        return classify(p, depth + 1) if depth < 3 else []
    if len(k) >= 7 and not any(ch.isdigit() for ch in k):  # "San Francsico"
        close = get_close_matches(k, CITY_KEYS, n=1, cutoff=0.88)
        if close:
            return [("city", CITY[close[0]][0])]
    if (
        _is_addressy(tok)
        or len(tok.split()) > 4
        or not re.fullmatch(r"[^\W\d_][\w .'\u2019-]*", tok)
    ):
        return []
    return [("unknown", _pretty(tok))]


# --------------------------------------------------------------------------- #
# SEGMENT PARSER
# --------------------------------------------------------------------------- #
class Unit:
    __slots__ = ("city", "country", "extra", "region", "state")

    def __init__(self):
        self.city = self.state = self.country = self.region = None
        self.extra: list[str] = []

    def empty(self):
        return not (self.city or self.state or self.country or self.region)


def _protect_hyphens(s: str) -> str:
    for name in _HYPHEN_NAMES:
        s = re.sub(re.escape(name), name.replace("-", "\x00"), s, flags=re.I)
    return s


def _split_tokens(seg: str) -> list[str]:
    seg = _protect_hyphens(seg)
    # hyphens with a space on either side always split ("Tx - Austin", "US- New York")
    parts = re.split(r"\s*,\s*|\s+-\s*|\s*-\s+", seg)
    out = []
    for p in parts:
        if (
            "-" in p
        ):  # unspaced hyphen: "US-CA-Dublin", "Atlanta-GA-Howell Mill Road", "AR-Little Rock"
            bits = p.split("-")
            code = bits[0].strip()
            if (
                code in ISO2
                and len(bits) > 1
                and (
                    _country(bits[1]) or _key(bits[1]) in FOREIGN or _province(bits[1])
                )
            ):
                bits[0] = ISO2[code]  # "IL-Israel" is Israel, not Illinois
            if (
                bits[0] != code
                or _country(bits[0].strip())
                or _state(bits[0].strip())
                or any(
                    len(b.strip()) == 2 and b.strip().upper() in CODE_TO_NAME
                    for b in bits[1:]
                )
            ):
                out.extend(bits)
                continue
        out.append(p)
    return [t.replace("\x00", "-") for t in out]


def _parse_segment(seg: str) -> list[Unit]:
    toks: list[tuple[str, str]] = []
    for t in _split_tokens(seg):
        toks.extend(classify(t))
    if any(k == "foreign" and FOREIGN[v][1] == "India" for k, v in toks):
        toks = [t for t in toks if t != ("state", "IN")]  # "IN - Bangalore"
    has_known_city = any(kind in ("city", "foreign") for kind, _ in toks)

    units: list[Unit] = []
    u = Unit()

    def flush():
        nonlocal u
        if not u.empty():
            units.append(u)
        u = Unit()

    for i, (kind, val) in enumerate(toks):
        nxt = toks[i + 1][0] if i + 1 < len(toks) else None
        if kind == "region":
            flush()
            u.region = val
            flush()
        elif kind == "country":
            if u.country and u.country != val:
                flush()
            u.country = val
            if u.city or u.state:
                flush()  # "Austin, TX, US, Boston, MA, US" -> two units
        elif kind in ("state", "province"):
            if kind == "state":
                if u.state == val or (u.country and u.country != US):
                    continue  # repeated state, or "Toronto, ON, CA" / "Berlin, BE, DE" (country codes)
                if u.state:
                    flush()
                u.state = val
                u.country = u.country or US
            else:
                if u.state:
                    flush()
                u.state = val
                u.country = u.country or "Canada"
        elif kind in ("city", "foreign"):
            if val == NYC and u.city and not u.state:  # "New York, New York"
                u.state = "NY"
                continue
            if u.city:
                flush()
            if kind == "foreign":
                u.city = FOREIGN[val][0]
                u.country = u.country or FOREIGN[val][1]
            else:
                u.city = val
        elif (
            len(val) > 3
        ):  # unknown; 1-3 letter leftovers like "M", "ES", "VIC" are noise
            if u.city:
                u.extra.append(val)
            elif nxt in ("state", "country", "province") or not has_known_city:
                u.city = val
            # else: dropped (e.g. company name before a real city)
    flush()
    return units


def _render(u: Unit) -> tuple[str, bool]:
    """-> (text, needs_review)"""
    if u.region:
        return u.region, False
    if u.country and u.country != US:
        parts = [u.city, *u.extra, u.state, u.country]
        return ", ".join(dict.fromkeys(p for p in parts if p)), False

    city, state = u.city, u.state
    if city and not state and FILL_STATE_FROM_CITY:
        state = CITY_STATE.get(city)
    if city == NYC and state in (None, "NY"):
        return f"{NYC}, {US}", False
    if city == "Washington" or (not city and state == "DC"):
        return f"Washington, DC, {US}", False
    if city:
        if not state and city not in CITY_STATE and not u.country:
            return city, True  # can't tell it's US; leave it bare and flag it
        return ", ".join(
            p for p in [city, state, US] if p
        ), not state and city not in CITY_STATE
    if state:
        return f"{state}, {US}", False
    return US, False


# --------------------------------------------------------------------------- #
# PUBLIC API
# --------------------------------------------------------------------------- #
class Result(NamedTuple):
    places: list[str]
    work_mode: str  # "Onsite" | "Remote" | "Hybrid" | ""
    review: bool  # True = something wasn't recognised; consider an OVERRIDES entry


def _ovr_key(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip(" ;,")


_OVR = {_ovr_key(k): v for k, v in OVERRIDES.items()}


def work_mode(*texts: str) -> str:
    found = {m for t in texts if t for m, rx in _MODE_RE.items() if rx.search(t)}
    if len(found) > 1:
        return "Hybrid"  # e.g. "remote or onsite", "hybrid / remote"
    return found.pop() if found else ""


_MACRONS = str.maketrans("āīūĀĪŪ", "aiuAIU")


def _clean_segment(seg: str) -> str:
    seg = seg.translate(_MACRONS)  # "Mahārāshtra"
    seg = seg.replace("\u2013", "-").replace("\u2014", "-").replace("_", " ")
    seg = _ANY_MODE_RE.sub(" ", seg)
    seg = re.sub(r"\bonly\b|\bno city\b", " ", seg, flags=re.I)
    seg = re.sub(
        r"\bmetro(?:politan)?(?:\s+area)?\b|\bgreater\b|\barea\b(?<!bay area)",
        " ",
        seg,
        flags=re.I,
    )
    seg = re.sub(
        r"\bwashington[\s,.-]*(?:d\.?\s?c\.?|district of columbia)(?![a-z])",
        "Washington DC",
        seg,
        flags=re.I,
    )
    seg = re.sub(
        r"\b(?:d\.?\s?c\.?|district of columbia)[\s,.-]*washington\b",
        "Washington DC",
        seg,
        flags=re.I,
    )
    seg = re.sub(r"\b\d{5}(?:-\d{4})?\b", " ", seg)  # zip codes
    return re.sub(r"\s+", " ", seg).strip(" ,-")


@cache  # the same raw strings repeat across thousands of jobs
def _parse(raw_text: str) -> tuple[tuple[str, ...], bool]:
    """-> (places, needs review). Ignores the title."""
    out: list[str] = []
    review = False

    def add(text: str) -> None:
        if text and text not in out:
            out.append(text)

    def add_all(joined: str) -> None:  # an OVERRIDES value: "A; B"
        for t in joined.split(";"):
            add(t.strip())

    if (hit := _OVR.get(_ovr_key(raw_text))) is not None:
        add_all(hit)
    for piece in [] if hit is not None else raw_text.split(";"):
        if (hit := _OVR.get(_ovr_key(piece))) is not None:
            add_all(hit)
            continue
        piece = re.sub(r"\(([^)]*)\)", r", \1,", piece)  # "(HQ)", "Remote (Sweden)"
        for seg in re.split(r"(?<!,)\s+(?:or|Or)\s+|\s*/\s*|\s+&\s+", piece):
            cleaned = _clean_segment(seg)
            hit = _OVR.get(_ovr_key(seg), _OVR.get(_ovr_key(cleaned)))
            if hit is not None:
                add_all(hit)
            elif _GENERIC.fullmatch(cleaned):
                add(MULTIPLE)
            else:
                for unit in _parse_segment(cleaned):
                    text, needs_review = _render(unit)
                    review = review or needs_review
                    add(text)

    if US in out and any(o.endswith(US) and o != US for o in out):
        out.remove(US)  # a bare "United States" is redundant next to real places
    if (
        not out
        and raw_text.strip()
        and not work_mode(raw_text)
        and raw_text.strip().lower() not in JUNK
    ):
        review = True  # something was there but nothing came out of it
    return tuple(out), review


def normalize_locations(raw: str | Iterable[str], title: str = "") -> Result:
    """raw: one string (";"-separated) or a list of strings. The title is only used
    to spot "(Remote)" / "(Hybrid)" for the work mode."""
    raw_text = raw if isinstance(raw, str) else "; ".join(str(x) for x in raw if x)
    places, review = _parse(raw_text)
    mode = work_mode(raw_text, title)
    if mode == "Remote" and not (places and all(is_non_us(p) for p in places)):
        return Result(
            [REMOTE_US], mode, review
        )  # a remote job abroad keeps its country
    return Result(list(places), mode, review)


_NOT_US = {c for c in COUNTRIES if c != US} | {
    "Europe",
    "Asia",
    "EMEA",
    "APAC",
    "LATAM",
}


def is_known_place(text: str) -> bool:
    """A US city or state, with or without each other ('Austin', 'TX', 'Austin TX')."""
    head, _, tail = text.rpartition(" ")
    if head and _state(tail):
        text = head
    return bool(_state(text) or _key(text) in CITY or _key(text) in NYC_KEYS)


def is_non_us(place: str) -> bool:
    """True only when we KNOW the place is outside the US (it ends in a non-US
    country or region). Places we couldn't pin down are not 'non-US', so those jobs stay."""
    return place.rsplit(", ", 1)[-1] in _NOT_US
