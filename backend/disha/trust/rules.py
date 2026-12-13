"""Agent 3 rule engine: scores an offer/scheme/platform description. Deterministic; every flag has a plain reason.

The verdict is never "safe". The best answer is "no red flags found", which still tells the user to verify.
"""
from __future__ import annotations

import difflib
import re
from urllib.parse import urlparse

from .. import config

# (id, regex, weight, text, critical)
RULES = [
    ("asks_otp_or_remote", r"\b(otp|pin|cvv|anydesk|teamviewer|quicksupport|screen share|remote access|install (this )?apk)\b", 60,
     "It asks for an OTP, PIN, remote access or an app install. No genuine investment or bank ever needs these.", True),
    ("pay_to_withdraw", r"(pay|deposit).{0,30}(tax|fee|charge|gst|commission).{0,30}(withdraw|release|unlock|receive)|"
                        r"(withdraw|release).{0,30}(after|by) pay", 55,
     "You are asked to pay a fee or tax before you can withdraw. This is a classic scam step.", True),
    ("double_money", r"\b(double[sd]?|doubling|triple[sd]?|tripling)\b.{0,25}(money|investment|amount)|money (will )?(double|triple)", 45,
     "It promises to double or triple your money.", True),
    ("guaranteed", r"\b(guaranteed|assured|fixed (monthly |weekly |daily )?(returns?|income|profit)|sure[- ]?shot|risk[- ]?free|zero risk|no risk|100% safe|100% profit)\b", 25,
     "It promises guaranteed or risk-free returns. Real investments with real returns always carry risk.", False),
    ("referral_chain", r"\b(refer|referral|add (members|friends)|join (my|our) team|network marketing|mlm|chain|downline|commission for (each|every))\b", 30,
     "Your income depends on bringing in other people, which is how pyramid schemes work.", False),
    ("pressure", r"\b(limited (time|slots|seats)|last chance|only today|hurry|expires (today|tonight)|act now|few slots left)\b", 15,
     "It pressures you to decide quickly.", False),
    ("private_channel", r"\b(whatsapp|telegram|signal)\b.{0,40}\b(group|channel|tips?|calls?)\b|\bdm me\b|\bcontact (only )?on (whatsapp|telegram)\b", 20,
     "The offer lives in a private chat group instead of an official, registered channel.", False),
    ("unknown_crypto_launch", r"\b(presale|pre[- ]sale|pre[- ]launch|airdrop|new (coin|token)|ico|launching soon|before listing|moon)\b", 25,
     "It is a new or pre-launch coin or token, which is where most crypto losses and rug-pulls happen.", False),
    ("task_job", r"\b(like|subscribe|rate|review).{0,25}(earn|per task|per video)|task (based )?(job|work)|work from home.{0,25}(earn|per day)|prepaid task", 40,
     "It pays you to do small online tasks and asks you to deposit money first. This is a common job scam.", False),
    ("kyc_link", r"\b(kyc|pan|aadhaar).{0,30}(expire|expired|update|suspend|block).{0,40}(link|click|call)|click (the )?link.{0,40}(kyc|account)", 40,
     "A message says your KYC or account will be blocked unless you click a link. Banks do not do this.", False),
    ("instant_loan", r"\b(instant loan|loan without (documents|cibil|credit check)|pre[- ]?approved loan.{0,20}(fee|processing))\b", 30,
     "It offers a loan with no checks and may ask for a fee first.", False),
    ("claims_regulator", r"\b(sebi|rbi|irdai|government)[ -](registered|approved|certified|authori[sz]ed)\b", 0,
     "It claims regulator approval. Claims are free to make, so this needs checking on the regulator's own site.", False),
    ("secret_algo", r"\b(secret (algorithm|strategy|formula)|ai (trading )?bot|auto[- ]?trading (bot|software)|arbitrage bot)\b", 25,
     "It sells a secret trading bot or algorithm that 'cannot lose'.", False),
]
CRYPTO_WORDS = r"\b(crypto|coin|token|bitcoin|btc|ethereum|eth|defi|nft|web3|binance|wazirx|coindcx)\b"
FOREX_WORDS = r"\b(forex|fx trading|currency trading|binary options?|cfd)\b"
TIP_WORDS = r"\b(stock tips?|sure[- ]?shot|intraday tips?|f&o tips?|option tips?|trading signals?|premium calls?)\b"
SUSPICIOUS_TLDS = {"xyz", "top", "click", "online", "site", "icu", "vip", "buzz", "cfd", "live", "shop", "link", "work", "club"}
SECOND_LEVEL = {"co.in", "gov.in", "org.in", "nic.in", "net.in", "ac.in", "res.in", "com.au", "co.uk"}

REG_FORMATS = [  # (label, regex, regulator, where to verify)
    ("SEBI stock broker", r"^INZ\d{9}$", "SEBI", "SEBI registered intermediaries search"),
    ("SEBI research analyst", r"^INH\d{9}$", "SEBI", "SEBI registered intermediaries search"),
    ("SEBI investment adviser", r"^INA\d{9}$", "SEBI", "SEBI registered intermediaries search"),
    ("SEBI portfolio manager", r"^INP\d{9}$", "SEBI", "SEBI registered intermediaries search"),
    ("AMFI distributor (ARN)", r"^ARN[- ]?\d{3,7}$", "AMFI", "AMFI's ARN search"),
    ("RBI NBFC certificate", r"^[BN]-\d{2}\.\d{5}$", "RBI", "RBI's list of registered NBFCs"),
]
GUIDE = {
    "SEBI": "Search the exact name and registration number in SEBI's registered-intermediaries search on sebi.gov.in.",
    "RBI": "Check RBI's list of banks, NBFCs and (for loan apps) its list of digital lending apps on rbi.org.in. Report unauthorised deposit-taking on RBI's Sachet portal.",
    "IRDAI": "Check the insurer or intermediary on irdai.gov.in.",
    "AMFI": "Check the ARN on amfiindia.com, and buy funds from the AMC's own site or MF Central.",
    "MCA": "Search the company on mca.gov.in: is it real, active, and in the business it claims?",
    "BANK": "Do not click the link. Open your bank's own app or call the number printed on your card or passbook.",
    "JOB": "A genuine employer never asks you to deposit money to earn. Check the company on mca.gov.in and on its own website.",
}


def registrable_domain(url_or_domain: str) -> str:
    s = url_or_domain.strip().lower()
    host = urlparse(s if "://" in s else "//" + s).hostname or ""
    host = host.removeprefix("www.")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def domain_check(url: str | None, official_domains: dict[str, str]) -> dict | None:
    """official_domains: {domain: entity name}. Detects look-alikes, odd endings and missing https."""
    if not url:
        return None
    dom = registrable_domain(url)
    out = {"domain": dom, "flags": [], "matches_official": official_domains.get(dom)}
    if out["matches_official"]:
        return out
    label = dom.split(".")[0]
    for od, name in official_domains.items():
        olabel = od.split(".")[0]
        if difflib.SequenceMatcher(None, label, olabel).ratio() >= 0.8 or (olabel in label and len(label) > len(olabel)):
            out["flags"].append(f"'{dom}' looks like {name}'s real site ({od}) but is not it.")
            break
    tld = dom.rsplit(".", 1)[-1]
    if tld in SUSPICIOUS_TLDS:
        out["flags"].append(f"'.{tld}' websites are very cheap to register and common in scam sites.")
    if url.lower().startswith("http://"):
        out["flags"].append("The site does not use https.")
    return out


def check_registration(reg_no: str | None) -> dict | None:
    if not reg_no:
        return None
    clean = reg_no.strip().upper().replace(" ", "")
    for label, pat, reg, where in REG_FORMATS:
        if re.match(pat, clean):
            return {"reg_no": clean, "format_ok": True, "type": label, "regulator": reg,
                    "message": f"The number has the right format for a {label}. A correct format is not proof: confirm it in the {where}, "
                               "and check that the name and website listed there match this offer."}
    return {"reg_no": clean, "format_ok": False, "type": None, "regulator": None,
            "message": "This registration number does not match any common regulator format. Treat it as unverified."}


def parse_returns(text: str) -> list[dict]:
    """'3% per week', '30% monthly', '2% a day', '15% per annum' -> annualised simple percentage."""
    out = []
    per = {"day": 365, "daily": 365, "week": 52, "weekly": 52, "month": 12, "monthly": 12, "mth": 12, "year": 1,
           "yearly": 1, "annum": 1, "annual": 1, "pa": 1, "p.a": 1}
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%\s*(?:(?:per|a|every|/)\s*)?(day|daily|week|weekly|month|monthly|mth|year|yearly|annum|annual|p\.?a)\b", text.lower()):
        pct, unit = float(m.group(1)), m.group(2).replace(".", "")
        out.append({"text": m.group(0), "annual_pct": round(pct * per.get(unit, 1), 1)})
    return out


def classify_kind(text: str) -> list[str]:
    low, kinds = text.lower(), []
    if re.search(CRYPTO_WORDS, low): kinds.append("crypto")
    if re.search(FOREX_WORDS, low): kinds.append("forex_trading")
    if re.search(TIP_WORDS, low): kinds.append("tip_group")
    if re.search(r"\b(loan)\b", low): kinds.append("loan_app")
    if re.search(RULES[9][1], low): kinds.append("task_job")
    if re.search(RULES[10][1], low): kinds.append("kyc_phishing")
    if not kinds and re.search(r"\b(invest\w*|scheme|plan|returns?|deposit|fund|profit|earn\w*|income|per (day|week|month))\b", low): kinds.append("investment_scheme")
    return kinds or ["unknown"]


def verdict_for(score: float, critical: bool) -> str:
    v = next(name for lo, name in config.TRUST_VERDICTS if score >= lo)
    return "likely_scam" if critical and v in ("no_red_flags_found", "caution", "high_risk") else v


def assess(text: str, url: str | None = None, reg_no: str | None = None, official_domains: dict | None = None,
           promised_return: float | None = None, period: str | None = None) -> dict:
    """Pure function: text/URL/registration -> flags, score, verdict, kinds."""
    flags, score, critical = [], 0.0, False
    for rid, pat, weight, why, crit in RULES:
        if re.search(pat, text.lower()):
            flags.append({"id": rid, "text": why, "weight": weight})
            score += weight
            critical = critical or crit
    kinds = classify_kind(text)

    returns = parse_returns(text)
    if promised_return is not None:
        per = {"day": 365, "week": 52, "month": 12, "year": 1}.get(period or "year", 1)
        returns.append({"text": f"{promised_return}% per {period or 'year'}", "annual_pct": round(promised_return * per, 1)})
    guaranteed = any(f["id"] == "guaranteed" for f in flags)
    for r in returns:
        if r["annual_pct"] > config.ANY_RETURN_MAX_ANNUAL or (guaranteed and r["annual_pct"] > config.GUARANTEED_RETURN_MAX_ANNUAL):
            w = 35 if r["annual_pct"] > 60 else 25
            flags.append({"id": "unrealistic_return", "weight": w,
                          "text": f"'{r['text']}' works out to about {r['annual_pct']:.0f}% a year. Returns that high cannot be promised safely."})
            score += w
            break

    dc = domain_check(url, official_domains or {})
    if dc:
        for f in dc["flags"]:
            w = 40 if "looks like" in f else 10
            flags.append({"id": "domain", "text": f, "weight": w})
            score += w
    rc = check_registration(reg_no)
    if rc and not rc["format_ok"]:
        flags.append({"id": "bad_registration", "text": rc["message"], "weight": 20})
        score += 20
    claims = any(f["id"] == "claims_regulator" for f in flags)
    if claims and not reg_no:
        flags.append({"id": "claim_without_number", "weight": 15,
                      "text": "It says it is registered but gives no registration number you can check."})
        score += 15
    if "crypto" in kinds:
        score = max(score, 40)                           # unregulated asset: never below "high risk"
    if "forex_trading" in kinds:
        flags.append({"id": "forex", "weight": 30,
                      "text": "Online forex and binary-options platforms are largely unauthorised for Indian residents (RBI keeps an Alert List of such platforms)."})
        score += 30
    score = min(100.0, score)
    return {"risk_score": round(score), "verdict": verdict_for(score, critical), "flags": flags, "kinds": kinds,
            "returns": returns, "domain_check": dc, "registration_check": rc, "claims_regulator": claims}
