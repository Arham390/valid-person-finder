"""
query_builder.py
----------------
Builds smart search queries from a company name and designation.

Responsibilities:
  - Map short aliases (e.g. "CEO") to full titles (e.g. "Chief Executive Officer")
  - Generate 2–3 query variations to maximise search coverage
"""

from typing import List


# ---------------------------------------------------------------------------
# Alias → Full Title mapping
# ---------------------------------------------------------------------------

DESIGNATION_ALIASES: dict[str, str] = {
    # C-Suite
    "CEO": "Chief Executive Officer",
    "CFO": "Chief Financial Officer",
    "COO": "Chief Operating Officer",
    "CTO": "Chief Technology Officer",
    "CMO": "Chief Marketing Officer",
    "CPO": "Chief Product Officer",
    "CHRO": "Chief Human Resources Officer",
    "CRO": "Chief Revenue Officer",
    "CLO": "Chief Legal Officer",
    "CSO": "Chief Strategy Officer",
    "CDO": "Chief Data Officer",
    "CISO": "Chief Information Security Officer",
    "CIO": "Chief Information Officer",

    # VP-level
    "VP": "Vice President",
    "SVP": "Senior Vice President",
    "EVP": "Executive Vice President",
    "AVP": "Assistant Vice President",

    # Director-level
    "MD": "Managing Director",
    "GM": "General Manager",

    # Common short forms
    "CCO": "Chief Commercial Officer",
    "CGO": "Chief Growth Officer",
    "CAO": "Chief Analytics Officer",
    "CBDO": "Chief Business Development Officer",
}


def expand_designation(designation: str) -> str:
    """
    Expand a short designation alias to its full title.
    Falls back to the original string if no alias is found.

    Examples
    --------
    >>> expand_designation("CEO")
    'Chief Executive Officer'
    >>> expand_designation("Chief Executive Officer")
    'Chief Executive Officer'
    >>> expand_designation("Founder & CMO")
    'Founder & Chief Marketing Officer'
    """
    upper = designation.strip().upper()

    # Direct match
    if upper in DESIGNATION_ALIASES:
        return DESIGNATION_ALIASES[upper]

    # Partial word-level expansion (e.g. "Founder & CMO" → "Founder & Chief Marketing Officer")
    words = designation.split()
    expanded = []
    for word in words:
        clean = word.strip("&,|").upper()
        expanded.append(DESIGNATION_ALIASES.get(clean, word))
    return " ".join(expanded)


# ---------------------------------------------------------------------------
# Query generation
# ---------------------------------------------------------------------------

def build_queries(company: str, designation: str) -> List[str]:
    """
    Return a list of 3 diverse search query strings for the given
    company + designation combination.

    Query strategy
    --------------
    1. Short form  : ``"<company> <short_designation>"``
       – Broad, catches snippets with common abbreviations.

    2. Full title  : ``"<company> <full_designation> site:linkedin.com"``
       – Targets LinkedIn result snippets which are highly reliable.

    3. Name-hunting: ``"<company> <full_designation> founder OR director OR head"``
       – Falls back to news / press releases using a broader keyword net.

    Parameters
    ----------
    company : str
        Company name, e.g. ``"Facebook"``.
    designation : str
        Job title or alias, e.g. ``"CEO"`` or ``"Head of Partnerships"``.

    Returns
    -------
    List[str]
        Three distinct search query strings.

    Examples
    --------
    >>> build_queries("Facebook", "CEO")
    ['"Facebook" "CEO"',
     '"Facebook" "Chief Executive Officer" site:linkedin.com',
     '"Facebook" "Chief Executive Officer" name']
    """
    full_title = expand_designation(designation)
    short_form = designation.strip()

    queries = [
        # 1. Short / as-given form — broad sweep
        f'"{company}" "{short_form}"',

        # 2. Full title targeted at LinkedIn indexed pages
        f'"{company}" "{full_title}" site:linkedin.com',

        # 3. Full title with generic name-hunting keywords
        f'"{company}" "{full_title}" name',
    ]

    # Deduplicate while preserving order (short == full when already expanded)
    seen: set[str] = set()
    unique: List[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique.append(q)

    return unique


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_cases = [
        ("Facebook", "CEO"),
        ("Lions Sports Travel", "CEO"),
        ("SBC International Services", "Founder & CMO"),
        ("A2A YACHTING", "YACHT CHARTER & SALES DIRECTOR"),
        ("PONANT", "Chief Executive Officer, Americas"),
        ("FareHarbor", "Senior Account Executive, Mid Market"),
    ]

    for company, designation in test_cases:
        print(f"\n{'='*60}")
        print(f"Company    : {company}")
        print(f"Designation: {designation}")
        print(f"Expanded   : {expand_designation(designation)}")
        print("Queries:")
        for i, q in enumerate(build_queries(company, designation), 1):
            print(f"  {i}. {q}")
