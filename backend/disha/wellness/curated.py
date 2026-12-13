"""Curated, human-maintained list of places to invest. The LLM never recommends a platform from memory.

This is a SEED list: before launch, check each entry against the regulator's own site and fill in
`verified_on`. Add or remove entries here (or move them to the curated_platforms table later).
"""
CURATED = {
    "fd_rd": [
        {"name": "Scheduled commercial banks (SBI, other public and private banks)", "regulator": "RBI",
         "note": "Deposits up to the DICGC limit are insured; compare rates on the bank's own site or app.", "verified_on": None},
        {"name": "India Post Recurring Deposit / Time Deposit", "regulator": "Government of India", "note": "Government-run.", "verified_on": None},
    ],
    "debt_short": [
        {"name": "Debt mutual funds from AMC direct plans", "regulator": "SEBI",
         "note": "Buy from the AMC's own site or MF Central; check the riskometer.", "verified_on": None},
        {"name": "RBI Retail Direct (government securities)", "regulator": "RBI", "note": "Direct G-sec access.", "verified_on": None},
    ],
    "hybrid": [
        {"name": "Hybrid mutual funds from AMC direct plans", "regulator": "SEBI", "note": "Moderate risk.", "verified_on": None},
    ],
    "index_sip": [
        {"name": "Diversified index funds from AMC direct plans or MF Central", "regulator": "SEBI",
         "note": "Start small and step up yearly; check the SEBI registration of any platform you use.", "verified_on": None},
        {"name": "NPS via eNPS / authorised points of presence", "regulator": "PFRDA",
         "note": "Long-term retirement option with a lock-in.", "verified_on": None},
    ],
    "tax_saving_debt": [
        {"name": "PPF / Sukanya Samriddhi / NSC via India Post or authorised banks", "regulator": "Government of India",
         "note": "Government schemes; check the current rates and rules.", "verified_on": None},
    ],
    "stocks": [
        {"name": "SEBI-registered stock brokers (verify on SEBI's intermediary search)", "regulator": "SEBI",
         "note": "Check the registration number (INZ...) before opening an account.", "verified_on": None},
    ],
}


def platforms_for(kind: str) -> list[dict]:
    return CURATED.get(kind, [])
