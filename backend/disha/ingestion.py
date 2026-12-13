"""Statement ingestion: parse -> normalize -> mask -> categorize -> hash.  (CSV, Excel and text-based PDF.)

Gap detection and monthly aggregation work on the transactions that are already stored in the DB,
so overlapping uploads never double count.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pandas as pd

from . import config

# header aliases -> our standard column names (lower-cased, stripped before matching)
ALIASES = {
    "date": ["date", "txn date", "transaction date", "value date", "tran date"],
    "narration": ["narration", "description", "particulars", "remarks", "transaction remarks"],
    "debit": ["debit", "withdrawal", "withdrawal amt.", "withdrawal amt", "dr", "debit amount"],
    "credit": ["credit", "deposit", "deposit amt.", "deposit amt", "cr", "credit amount"],
    "balance": ["balance", "closing balance", "running balance"],
}


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _to_number(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(",", "", regex=False).str.replace("₹", "", regex=False).str.strip()
    return pd.to_numeric(cleaned, errors="coerce").fillna(0.0)


def mask_numbers(text: str) -> str:
    """Mask account/card-like digit runs (9+ digits), keep the last four."""
    return re.sub(r"\d{9,}", lambda m: "X" * (len(m.group()) - 4) + m.group()[-4:], str(text))


def categorize(narration: str, is_credit: bool, user_rules: list[tuple[str, str]] | None = None) -> tuple[str, str]:
    """Keyword rules first (user corrections win), then the default. Returns (category, source)."""
    n = f" {str(narration).lower()} "
    for kw, cat in (user_rules or []):
        if config.has_kw(n, kw.lower()):
            return cat, "user"
    for cat, kws in config.CATEGORY_RULES:
        if any(config.has_kw(n, kw) for kw in kws):
            return cat, "rule"
    return ("other_income" if is_credit else "other"), "rule"


_STOP = {"upi", "neft", "imps", "rtgs", "payment", "transfer", "debit", "credit", "card", "pos", "atm", "from", "to", "via", "ref", "txn", "bank",
         "purchase", "online", "pay", "paid", "the", "and", "ach", "nach", "mandate"}


def rule_keyword(narration: str) -> str | None:
    """The most telling word in a narration (a merchant name), used to remember a user's category correction."""
    words = [w for w in re.findall(r"[a-z]{4,}", str(narration).lower()) if w not in _STOP]
    return max(words, key=len) if words else None


def _is_header(low: list[str]) -> bool:
    hits = sum(1 for names in ALIASES.values() if any(c in names for c in low))
    return hits >= 4


def _read_pdf(path: Path) -> pd.DataFrame:
    try:
        import pdfplumber
        rows, header = [], None
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables():
                    for row in table:
                        cells = [(c or "").replace("\n", " ").strip() for c in row]
                        low = [c.lower() for c in cells]
                        if header is None:
                            if _is_header(low):
                                header = cells
                            continue
                        if low == [h.lower() for h in header] or len(cells) != len(header):
                            continue
                        rows.append(cells)
        if header is not None and rows:
            return pd.DataFrame(rows, columns=header, dtype=str)
    except Exception as e:
        raise ValueError(f"Could not read {path.name}. It may be password-protected or scanned. Download the statement as CSV or Excel instead.") from e
    raise ValueError(f"Could not find a transaction table in {path.name}. Download the statement as CSV or Excel instead.")


def parse_statement(path: str | Path, user_rules: list[tuple[str, str]] | None = None) -> pd.DataFrame:
    """Read a CSV or Excel statement into the standard columns:
    date, narration, debit, credit, balance, txn_hash, category, category_source."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        raw = pd.read_excel(path, dtype=str)
    elif path.suffix.lower() == ".csv":
        raw = pd.read_csv(path, dtype=str)
    elif path.suffix.lower() == ".pdf":
        raw = _read_pdf(path)
    else:
        raise ValueError(f"Unsupported file type '{path.suffix}'. Upload a CSV, Excel or PDF statement.")

    lookup = {c.strip().lower(): c for c in raw.columns}
    cols: dict[str, str] = {}
    for std, names in ALIASES.items():
        hit = next((lookup[n] for n in names if n in lookup), None)
        if hit is None:
            raise ValueError(f"Could not find a '{std}' column in {path.name}. Columns found: {list(raw.columns)}")
        cols[std] = hit

    df = pd.DataFrame({
        "date": pd.to_datetime(raw[cols["date"]], dayfirst=True, errors="coerce"),
        "narration": raw[cols["narration"]].fillna("").map(mask_numbers),
        "debit": _to_number(raw[cols["debit"]]),
        "credit": _to_number(raw[cols["credit"]]),
        "balance": _to_number(raw[cols["balance"]]),
    })
    df = df.dropna(subset=["date"]).reset_index(drop=True)       # drops header repeats / footers
    df = df[(df["debit"] > 0) | (df["credit"] > 0)].reset_index(drop=True)
    if df.empty:
        raise ValueError(f"No transactions found in {path.name}.")

    df["txn_hash"] = [
        hashlib.sha256(f"{r.date.date()}|{r.debit:.2f}|{r.credit:.2f}|{r.narration.lower()}|{r.balance:.2f}".encode()).hexdigest()
        for r in df.itertuples(index=False)
    ]
    cat = [categorize(r.narration, r.credit > 0, user_rules) for r in df.itertuples(index=False)]
    df["category"] = [c for c, _ in cat]
    df["category_source"] = [s for _, s in cat]
    return df.drop_duplicates(subset="txn_hash").reset_index(drop=True)


# ----------------------------------------------------------------------------------------
# Checks on the stored transactions
# ----------------------------------------------------------------------------------------
def find_gaps(tx: pd.DataFrame) -> dict:
    """Missing months between the first and last transaction, plus running-balance breaks."""
    if tx.empty:
        return {"missing_months": [], "balance_breaks": [], "first": None, "last": None}
    first, last = tx["txn_date"].min(), tx["txn_date"].max()
    all_months = pd.period_range(first, last, freq="M")
    present = set(tx["txn_date"].dt.to_period("M"))
    missing = [str(m) for m in all_months if m not in present]

    breaks = []
    prev_balance = None
    for r in tx.itertuples(index=False):
        if prev_balance is not None:
            expected = prev_balance + r.credit - r.debit
            if abs(expected - r.balance) > config.BALANCE_TOLERANCE:
                breaks.append({"date": r.txn_date.date().isoformat(), "expected": round(expected, 2),
                               "found": round(r.balance, 2)})
        prev_balance = r.balance
    return {"missing_months": missing, "balance_breaks": breaks,
            "first": first.date().isoformat(), "last": last.date().isoformat()}


def monthly_actuals(tx: pd.DataFrame, window: int = config.ACTUAL_WINDOW_MONTHS) -> dict:
    """Average monthly debit per category over the last `window` months that have data."""
    if tx.empty:
        return {"months_used": [], "avg_by_category": {}, "avg_total_spend": 0.0, "avg_income": 0.0}
    t = tx.copy()
    t["month"] = t["txn_date"].dt.to_period("M")
    months = sorted(t["month"].unique())[-window:]
    t = t[t["month"].isin(months)]
    n = len(months)
    debit = t[t["debit"] > 0].groupby("category")["debit"].sum() / n
    income = t[t["category"] == "salary"]["credit"].sum() / n
    return {"months_used": [str(m) for m in months],
            "avg_by_category": {k: round(float(v), 2) for k, v in debit.items()},
            "avg_total_spend": round(float(t["debit"].sum() / n), 2),
            "avg_income": round(float(income), 2)}
