"""
Valid Person Finder - Core Search & Extraction Engine
Cross-validation: Phase 1 discovers the name, Phase 2 independently verifies it.
"""
import re
import time
import requests
from bs4 import BeautifulSoup
from typing import Optional

try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

DESIGNATION_ALIASES = {
    "ceo":       ["Chief Executive Officer", "CEO"],
    "cfo":       ["Chief Financial Officer", "CFO"],
    "cto":       ["Chief Technology Officer", "CTO"],
    "coo":       ["Chief Operating Officer", "COO"],
    "cmo":       ["Chief Marketing Officer", "CMO"],
    "founder":   ["Founder", "Co-Founder"],
    "president": ["President", "President & CEO"],
    "director":  ["Director", "Managing Director"],
    "vp":        ["Vice President", "VP"],
    "manager":   ["Manager", "Senior Manager"],
    "chairman":  ["Chairman", "Chairperson"],
    "head":      ["Head of", "Head"],
    "partner":   ["Partner", "Partnerships"],
}

GENERIC_STOP = {
    'The','Chief','Executive','Officer','Vice','President','Senior','Junior',
    'Sales','Head','Director','Manager','Founder','Marketing','Co','Of','At',
    'International','Global','Corporate','Group','Company','Services','In',
    'Limited','Hotels','Hotel','Travel','Tours','Resort','Estate','For','And',
    'New','York','United','States','North','South','East','West','Or','By',
    'Financial','Technology','Operations','Business','Development','To','From',
    'Commercial','With','Its','This','That','Their','Our','His','Her','Also',
    'View','See','More','About','Login','Sign','Join','Connect','Follow',
    'Like','Share','Post','Profile','Page','Team','Management','Meet','Our',
    'Inc','Ltd','Llc','Gmbh','Srl','Bv','Ag','Sa','Plc','Spa',
    'Linkedin','Crunchbase','Wikipedia','Forbes','Bloomberg','Indeed',
    'January','February','March','April','May','June','July',
    'August','September','October','November','December',
    'Hiring','Apply','Jobs','Job','Position','Role','Open',
    'Read','Learn','Find','Contact','Email','Phone','Click',
}


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def _company_words(company: str) -> set:
    skip = {'and','of','at','the','&','for','in','by','a','an','to'}
    return {
        w.strip('&.,') for w in company.split()
        if w.strip('&.,').istitle() and w.strip('&.,').lower() not in skip and len(w) > 2
    }


def is_valid_name(first: str, last: str, company: str = "") -> bool:
    if not first or not last:
        return False
    if first in GENERIC_STOP or last in GENERIC_STOP:
        return False
    comp_words = _company_words(company)
    if first in comp_words or last in comp_words:
        return False
    if len(first) < 2 or len(last) < 2 or len(first) > 25 or len(last) > 30:
        return False
    name_re = re.compile(r"^[A-ZÀ-Ö][a-zA-ZÀ-öÀ-ÿ'\-]+$")
    if not name_re.match(first) or not name_re.match(last):
        return False
    return True


def source_authority(url: str) -> int:
    u = url.lower()
    if "linkedin.com/in/" in u:   return 10
    if "linkedin.com" in u:       return 8
    if "crunchbase.com" in u:     return 8
    if "wikipedia.org" in u:      return 7
    if any(x in u for x in ["bloomberg.com","forbes.com","reuters.com",
                              "techcrunch.com","businesswire.com",
                              "prnewswire.com","ft.com"]):
        return 6
    return 3


def fetch_page_text(url: str, timeout: int = 8) -> str:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        if resp.status_code != 200:
            return ""
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script","style","nav","footer","head"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)[:5000]
    except Exception:
        return ""


def get_designation_variants(designation: str) -> list:
    desig_lower = designation.lower().strip()
    variants = [designation]
    for key, aliases in DESIGNATION_ALIASES.items():
        if key in desig_lower:
            for a in aliases:
                if a not in variants:
                    variants.append(a)
            break
    return variants[:4]


def build_discovery_queries(company: str, designation: str) -> list:
    """Phase 1 queries — discover who holds this role."""
    variants = get_designation_variants(designation)
    v0 = variants[0]
    v1 = variants[1] if len(variants) > 1 else designation
    return [
        f'"{company}" "{v0}" site:linkedin.com',
        f'{company} {v0} name person',
        f'"{company}" "{v1}"',
        f'{company} {v0} appointed',
        f'who is {v0} of "{company}"',
    ]


def build_validation_queries(first: str, last: str, company: str, designation: str) -> list:
    """Phase 2 queries — independently verify the discovered name."""
    return [
        # Most direct: does this person's profile mention the company?
        f'"{first} {last}" "{company}"',
        # Does news confirm this person in this role?
        f'"{first} {last}" {company} {designation.split()[0]}',
        # LinkedIn profile confirmation
        f'"{first} {last}" site:linkedin.com "{company}"',
    ]


# ─────────────────────────────────────────────────────────────────────────────
# NAME EXTRACTION
# ─────────────────────────────────────────────────────────────────────────────

def extract_name_from_text(text: str, company: str, designation: str) -> Optional[tuple]:
    if not text:
        return None

    def valid(f, l):
        return is_valid_name(f, l, company)

    def best_pair(s: str) -> Optional[tuple]:
        candidates = re.findall(
            r'\b([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})\b', s
        )
        for f, l in candidates:
            if valid(f, l):
                return f, l
        return None

    role_kw = (r'(?:CEO|CFO|CTO|COO|CMO|Founder|Co-Founder|Director|President'
               r'|Manager|Chairman|Head|Partner|Officer)')

    # S1: LinkedIn-style title line — "Name - Role - Company"
    m = re.match(
        r'^([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20}(?:\s+[A-ZÀ-Ö]\.?)?\s+'
        r'[A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})\s*(?:[-–|])',
        text.strip()
    )
    if m:
        parts = m.group(1).strip().split()
        if len(parts) >= 2:
            f, l = parts[0], parts[-1]
            if valid(f, l):
                return f, l

    # S2: "Name - Role" or "Name | Role" anywhere in text
    for m in re.finditer(
        r'\b([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})\s*[-–|]',
        text
    ):
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S3: appointment verbs — "appoints/names/hires Name"
    m = re.search(
        r'(?:appoints?|names?|hires?|welcomes?|announces?|promotes?)\s+'
        r'([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})',
        text, re.IGNORECASE
    )
    if m:
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S4: Role keyword immediately followed by Name
    m = re.search(
        rf'(?:{re.escape(designation[:12])}|{role_kw})'
        rf'(?:\s+(?:of|for|at|and|&)\s+\S+){{0,3}}\s+'
        rf'([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{{1,20}})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{{1,25}})',
        text, re.IGNORECASE
    )
    if m:
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S5: Name followed by role keyword — "Name, Director of Sales, has been..."
    m = re.search(
        rf'([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{{1,20}})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{{1,25}})'
        rf'(?:,|\s+)(?:is|was|serves?|joined?|works?|who\s+heads?|,\s*)?'
        rf'\s*(?:the\s+)?(?:{re.escape(designation[:12])}|{role_kw})',
        text, re.IGNORECASE
    )
    if m:
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S5b: "Name, who heads/leads/runs..."
    m = re.search(
        r'([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})'
        r',?\s+who\s+(?:heads?|leads?|runs?|manages?|oversees?)',
        text, re.IGNORECASE
    )
    if m:
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S6: "Name is/was the Role"
    m = re.search(
        r'([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,20})\s+([A-ZÀ-Ö][a-zà-öÀ-ÿ\'\-]{1,25})'
        r'\s+(?:is|was|has been|became)\s+(?:the\s+)?(?:new\s+)?'
        r'(?:' + re.escape(designation[:12]) + r'|' + role_kw + r')',
        text, re.IGNORECASE
    )
    if m:
        f, l = m.group(1), m.group(2)
        if valid(f, l):
            return f, l

    # S7: Tight window (±120 chars) around role keyword
    desig_pos = text.lower().find(designation.lower()[:10])
    if desig_pos == -1:
        desig_pos = text.lower().find(designation.lower().split()[0])
    if desig_pos != -1:
        window = text[max(0, desig_pos - 120): desig_pos + 120]
        result = best_pair(window)
        if result:
            return result

    return None


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 1 — DISCOVERY
# ─────────────────────────────────────────────────────────────────────────────

def _run_search(queries: list, max_results: int = 5) -> list:
    """Execute a list of queries against DuckDuckGo, return deduplicated results."""
    raw = []
    with DDGS() as ddgs:
        for query in queries:
            try:
                time.sleep(0.6)
                raw.extend(list(ddgs.text(query, max_results=max_results)))
            except Exception:
                continue

    seen, unique = set(), []
    for r in raw:
        url = r.get("href", "")
        if url and url not in seen:
            seen.add(url)
            unique.append(r)
    return unique


def _extract_candidates(results: list, company: str, designation: str) -> list:
    """
    Extract all name candidates from a result set.
    Returns list of dicts: {first, last, url, authority, conf}
    """
    candidates = []
    results_sorted = sorted(results, key=lambda r: source_authority(r.get("href","")), reverse=True)

    for result in results_sorted[:12]:
        title   = result.get("title", "")
        snippet = result.get("body", "")
        url     = result.get("href", "")
        auth    = source_authority(url)

        name = (
            extract_name_from_text(title, company, designation)
            or extract_name_from_text(snippet, company, designation)
            or extract_name_from_text(title + " " + snippet, company, designation)
        )

        # Fetch page for high-authority sources if still no name
        if not name and auth >= 6:
            page = fetch_page_text(url)
            if page:
                name = extract_name_from_text(page, company, designation)

        if not name:
            continue

        first, last = name
        sl = (snippet + " " + title).lower()
        conf = 0.35
        conf += auth * 0.04
        if company.lower().split()[0] in sl: conf += 0.08
        if designation.lower()[:8] in sl:    conf += 0.08
        if "linkedin.com/in/" in url.lower(): conf += 0.05
        conf = min(round(conf, 2), 0.99)

        candidates.append({
            "first": first, "last": last,
            "url": url, "authority": auth, "conf": conf
        })

    return candidates


def _pick_best_from_candidates(candidates: list) -> Optional[dict]:
    """Vote across candidates — names confirmed by multiple sources win."""
    if not candidates:
        return None

    name_votes: dict = {}
    for c in candidates:
        key = f"{c['first'].lower()} {c['last'].lower()}"
        if key not in name_votes:
            name_votes[key] = {
                "first": c["first"], "last": c["last"],
                "url": c["url"], "conf": c["conf"],
                "votes": 0, "sources": []
            }
        name_votes[key]["votes"] += 1
        name_votes[key]["sources"].append(c["url"])
        # Keep highest-authority URL
        if c["authority"] > source_authority(name_votes[key]["url"]):
            name_votes[key]["url"] = c["url"]

    return max(name_votes.values(), key=lambda x: (x["votes"], x["conf"]))


# ─────────────────────────────────────────────────────────────────────────────
# PHASE 2 — CROSS-VALIDATION
# ─────────────────────────────────────────────────────────────────────────────

def _cross_validate(first: str, last: str, company: str, designation: str) -> dict:
    """
    Run a completely independent search to verify the discovered name.
    Returns validation result dict.
    """
    queries = build_validation_queries(first, last, company, designation)
    results = _run_search(queries, max_results=4)

    confirmed      = False
    second_source  = None
    name_mentioned = False
    role_confirmed = False

    full_name_lower = f"{first} {last}".lower()

    for r in results:
        title   = r.get("title", "").lower()
        snippet = r.get("body",  "").lower()
        url     = r.get("href",  "")
        combined = title + " " + snippet

        # Check if name appears in this independent result
        if full_name_lower in combined or (first.lower() in combined and last.lower() in combined):
            name_mentioned = True
            # Extra: does the result also mention company + role?
            company_word = company.lower().split()[0]
            desig_word   = designation.lower().split()[0]
            if company_word in combined:
                confirmed = True
                second_source = url
                if desig_word in combined:
                    role_confirmed = True
                break

    # Calculate confidence boost from validation
    if confirmed and role_confirmed:
        boost = 0.20   # name + company + role all confirmed
    elif confirmed:
        boost = 0.12   # name + company confirmed
    elif name_mentioned:
        boost = 0.05   # name found but not linked to company
    else:
        boost = -0.10  # name not found anywhere independently — penalise

    return {
        "validated":       confirmed,
        "role_confirmed":  role_confirmed,
        "name_mentioned":  name_mentioned,
        "second_source":   second_source,
        "confidence_boost": boost,
        "validation_status": (
            "confirmed"   if confirmed and role_confirmed else
            "partial"     if confirmed or name_mentioned  else
            "unconfirmed"
        )
    }


# ─────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def search_person(company: str, designation: str) -> dict:
    """
    Two-phase search with cross-validation:
      Phase 1 — discover the person's name from multiple queries
      Phase 2 — independently verify with a fresh targeted search
    """

    # ── Phase 1: Discovery ────────────────────────────────────────────────────
    discovery_queries = build_discovery_queries(company, designation)
    discovery_results = _run_search(discovery_queries, max_results=5)

    if not discovery_results:
        return {
            "first_name": None, "last_name": None,
            "title": designation, "company": company,
            "source_url": None, "second_source_url": None,
            "confidence_score": 0.0,
            "validation_status": "no_results",
            "status": "no_results"
        }

    candidates = _extract_candidates(discovery_results, company, designation)

    if not candidates:
        return {
            "first_name": None, "last_name": None,
            "title": designation, "company": company,
            "source_url": discovery_results[0].get("href") if discovery_results else None,
            "second_source_url": None,
            "confidence_score": 0.0,
            "validation_status": "unconfirmed",
            "status": "name_not_extracted"
        }

    best = _pick_best_from_candidates(candidates)
    first, last = best["first"], best["last"]
    base_conf   = best["conf"]

    # Boost confidence if multiple Phase 1 sources already agree
    if best["votes"] >= 2:
        base_conf = min(base_conf + 0.08, 0.99)

    # ── Phase 2: Cross-Validation ─────────────────────────────────────────────
    validation = _cross_validate(first, last, company, designation)

    final_conf = min(round(base_conf + validation["confidence_boost"], 2), 0.99)
    final_conf = max(final_conf, 0.0)

    return {
        "first_name":        first,
        "last_name":         last,
        "title":             designation,
        "company":           company,
        "source_url":        best["url"],
        "second_source_url": validation["second_source"],
        "confidence_score":  final_conf,
        "validation_status": validation["validation_status"],
        "status":            "found"
    }
