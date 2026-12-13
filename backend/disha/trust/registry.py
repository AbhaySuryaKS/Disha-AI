"""Seed rows for the registry_entries table (PostgreSQL). The agent never "knows" a platform from memory:
it only recommends rows that exist in this table.

IMPORTANT: this is a starter list of regulators, official websites and well-known categories. Before launch,
open each source_url, confirm the entry, and fill in `verified_on` (a date). The agent shows that date to the user.
Add or remove rows with SQL; no code change needed.
"""
from __future__ import annotations

OFFICIAL = [  # kind=official_site: used to detect look-alike domains and to tell the user where to verify
    {"name": "SEBI", "kind": "official_site", "regulator": "SEBI", "domains": ["sebi.gov.in"], "url": "https://www.sebi.gov.in",
     "note": "Securities regulator. Check any broker, adviser or fund intermediary in SEBI's registered-intermediaries search."},
    {"name": "RBI", "kind": "official_site", "regulator": "RBI", "domains": ["rbi.org.in"], "url": "https://www.rbi.org.in",
     "note": "Banks, NBFCs and digital lenders. Report unauthorised deposit-taking on RBI's Sachet portal."},
    {"name": "IRDAI", "kind": "official_site", "regulator": "IRDAI", "domains": ["irdai.gov.in"], "url": "https://irdai.gov.in",
     "note": "Insurance regulator. Only buy policies from insurers on IRDAI's list."},
    {"name": "AMFI", "kind": "official_site", "regulator": "AMFI", "domains": ["amfiindia.com"], "url": "https://www.amfiindia.com",
     "note": "Mutual fund distributors (ARN) can be searched here."},
    {"name": "MCA (company registration)", "kind": "official_site", "regulator": "MCA", "domains": ["mca.gov.in"], "url": "https://www.mca.gov.in",
     "note": "Check that a company really exists and its status."},
    {"name": "Cyber Crime Portal", "kind": "official_site", "regulator": "MHA", "domains": ["cybercrime.gov.in"], "url": "https://cybercrime.gov.in",
     "note": "Report online fraud here, or call 1930 (National Cyber Crime Helpline)."},
    {"name": "Income Tax Department", "kind": "official_site", "regulator": "CBDT", "domains": ["incometax.gov.in"], "url": "https://www.incometax.gov.in", "note": ""},
    {"name": "NSE", "kind": "official_site", "regulator": "SEBI", "domains": ["nseindia.com"], "url": "https://www.nseindia.com", "note": ""},
    {"name": "BSE", "kind": "official_site", "regulator": "SEBI", "domains": ["bseindia.com"], "url": "https://www.bseindia.com", "note": ""},
    {"name": "MF Central", "kind": "official_site", "regulator": "SEBI/AMFI", "domains": ["mfcentral.com"], "url": "https://www.mfcentral.com", "note": ""},
    {"name": "RBI Retail Direct", "kind": "official_site", "regulator": "RBI", "domains": ["rbiretaildirect.org.in"], "url": "https://rbiretaildirect.org.in", "note": ""},
    {"name": "India Post", "kind": "official_site", "regulator": "Government of India", "domains": ["indiapost.gov.in"], "url": "https://www.indiapost.gov.in", "note": ""},
    {"name": "State Bank of India", "kind": "official_site", "regulator": "RBI", "domains": ["sbi.co.in"], "url": "https://sbi.co.in", "note": ""},
]

_SRC = {"SEBI": "https://www.sebi.gov.in", "RBI": "https://www.rbi.org.in", "AMFI": "https://www.amfiindia.com"}
ALTERNATIVES = [  # kind=alt_*: "similar but authorised" suggestions
    {"name": "Fixed or recurring deposit with a scheduled bank", "kind": "alt_fd_rd", "regulator": "RBI", "source_url": _SRC["RBI"],
     "note": "Deposits are insured up to the DICGC limit. Compare rates on the bank's own app or site."},
    {"name": "India Post Time Deposit / Recurring Deposit", "kind": "alt_fd_rd", "regulator": "Government of India",
     "source_url": "https://www.indiapost.gov.in", "note": "Government-run."},
    {"name": "PPF / Sukanya Samriddhi / NSC (via India Post or authorised banks)", "kind": "alt_govt_savings",
     "regulator": "Government of India", "source_url": "https://www.indiapost.gov.in", "note": "Check current rates and lock-in rules."},
    {"name": "RBI Retail Direct (government securities)", "kind": "alt_debt", "regulator": "RBI", "source_url": "https://rbiretaildirect.org.in",
     "note": "Direct access to government bonds and T-bills."},
    {"name": "Debt mutual funds (direct plans from the AMC or MF Central)", "kind": "alt_debt", "regulator": "SEBI", "source_url": "https://www.mfcentral.com",
     "note": "Check the riskometer."},
    {"name": "Diversified index funds (direct plans from the AMC or MF Central)", "kind": "alt_index_sip", "regulator": "SEBI",
     "source_url": "https://www.mfcentral.com", "note": "Start small, step up yearly. Market-linked, so returns are not guaranteed."},
    {"name": "NPS via eNPS or an authorised point of presence", "kind": "alt_index_sip", "regulator": "PFRDA",
     "source_url": "https://enps.nsdl.com", "note": "Retirement product with a lock-in."},
    {"name": "SEBI-registered stock broker (check the INZ registration number)", "kind": "alt_stocks", "regulator": "SEBI",
     "source_url": _SRC["SEBI"], "note": "Verify on SEBI's intermediary search before opening an account."},
    {"name": "Insurer licensed by IRDAI (buy from the insurer's own site or a licensed intermediary)", "kind": "alt_insurance",
     "regulator": "IRDAI", "source_url": "https://irdai.gov.in", "note": "Compare claim-settlement records."},
    {"name": "Loan from a bank or an RBI-registered NBFC (check RBI's list)", "kind": "alt_loan", "regulator": "RBI",
     "source_url": _SRC["RBI"], "note": "Never pay a fee to 'release' a loan."},
]


def seed_rows() -> list[dict]:
    return OFFICIAL + ALTERNATIVES


def ensure_seed(repo) -> None:
    """Insert the starter rows if the table is empty (never overwrites rows you have edited)."""
    if not repo.registry():
        repo.upsert_registry(seed_rows())
