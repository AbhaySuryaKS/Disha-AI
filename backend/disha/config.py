"""All thresholds and keyword maps in one place so they can be tuned (and shown to the user)."""
import re


def has_kw(text: str, kw: str) -> bool:
    """Keyword match that must start at a word boundary, so 'emi' does not match inside 'premium'
    and 'rent' does not match inside 'current'. Prefix matches still work ('grocer' -> 'groceries')."""
    return re.search(r"(?<![a-z0-9])" + re.escape(kw), text) is not None

# --- expense label -> fixed / flexible -------------------------------------------------
FIXED_KEYWORDS = [
    "rent", "grocer", "electricity", "internet", "wifi", "bill", "emi", "loan", "insurance",
    "premium", "school", "tuition", "fees", "sip", "maintenance", "phone", "medicine",
    "transport pass", "water", "gas",
]
FLEXIBLE_KEYWORDS = [
    "outside food", "eating out", "restaurant", "food delivery", "movie", "party", "shopping",
    "subscription", "entertainment", "travel", "trip", "gift", "gadget", "ott", "cafe",
    "clothes", "outing", "hobby",
]

# --- declared label -> statement category (so declared vs actual can be compared) -----
LABEL_TO_CATEGORY = [
    ("outside food", "food_outside"), ("eating out", "food_outside"), ("restaurant", "food_outside"),
    ("food delivery", "food_outside"), ("cafe", "food_outside"),
    ("grocer", "groceries"),
    ("rent", "rent"),
    ("movie", "entertainment"), ("entertainment", "entertainment"), ("party", "entertainment"),
    ("subscription", "entertainment"), ("ott", "entertainment"), ("outing", "entertainment"),
    ("travel", "travel"), ("trip", "travel"), ("cab", "travel"), ("fuel", "travel"),
    ("shopping", "shopping"), ("clothes", "shopping"), ("gadget", "shopping"),
    ("emi", "loan_emi"), ("loan", "loan_emi"),
    ("insurance", "insurance"), ("premium", "insurance"),
    ("sip", "investment"), ("invest", "investment"),
    ("electricity", "utilities"), ("internet", "utilities"), ("wifi", "utilities"),
    ("bill", "utilities"), ("phone", "utilities"), ("water", "utilities"), ("gas", "utilities"),
    ("medicine", "medical"), ("medical", "medical"),
    ("family", "family_transfer"), ("parents", "family_transfer"),
]

# --- statement narration -> category (first match wins, order matters) -----------------
CATEGORY_RULES = [
    ("salary", ["salary", "payroll", "sal cr"]),
    ("savings_transfer", ["savings transfer", "emergency fund", "own account", "self transfer"]),
    ("rent", ["rent", "landlord"]),
    ("investment", ["sip", "mutual fund", "zerodha", "groww", "recurring deposit", "ppf", "nps"]),
    ("loan_emi", ["emi", "loan"]),
    ("insurance", ["insurance", "lic ", "premium"]),
    ("groceries", ["bigbasket", "blinkit", "zepto", "dmart", "grocery", "more retail"]),
    ("food_outside", ["swiggy", "zomato", "restaurant", "cafe", "dominos", "mcdonald"]),
    ("entertainment", ["bookmyshow", "pvr", "inox", "netflix", "spotify", "hotstar", "prime video"]),
    ("travel", ["irctc", "makemytrip", "uber", "ola ", "redbus", "indigo"]),
    ("medical", ["hospital", "pharmacy", "apollo", "medplus", "clinic", "diagnostic"]),
    ("utilities", ["electricity", "bescom", "airtel", "jio", "broadband", "water bill", "gas"]),
    ("shopping", ["amazon", "flipkart", "myntra", "ajio"]),
    ("family_transfer", ["family", "mom", "dad", "parents"]),
    ("atm", ["atm", "cash wd"]),
]

# --- declared vs actual -----------------------------------------------------------------
MISMATCH_PCT = 0.25          # flag if |actual - declared| / declared > 25 %
MISMATCH_MIN_ABS = 500       # ... and the difference is at least this many rupees
ACTUAL_WINDOW_MONTHS = 3     # average the last N months that have data

# --- persona rules ------------------------------------------------------------------------
NEWCOMER_MAX_MONTHS = 12
NEWCOMER_MIN_SALARY_CREDITS = 4
SENDER_FAMILY_RATIO = 0.15
SPENDER_SAVINGS_RATE = 0.10
SPENDER_FLEX_SHARE = 0.35
SAVER_SAVINGS_RATE = 0.20

# --- sanity / eligibility -----------------------------------------------------------------
MAX_EXPENSE_TO_SALARY = 3.0
EMI_RATIO_LIMIT = 0.40
MIN_EMERGENCY_MONTHS_FOR_SIP = 3
MIN_SALARY_CREDITS_FOR_LOAN = 6
MAX_GAP_ROUNDS = 3           # how many times we ask for missing statements
BALANCE_TOLERANCE = 0.5      # rupees, for the running-balance check

# ===================== Agent 2: Wellness =====================================================
FIXED_CATS = {"rent", "groceries", "utilities", "insurance", "family_transfer"}   # loan_emi handled separately
FLEX_CATS = {"food_outside", "entertainment", "shopping", "travel", "atm", "other"}
IRREGULAR_CATS = {"medical"}                     # excluded from the budget baseline, handled as events
SAVING_CATS = {"investment", "savings_transfer"}

# --- DISHA's salary rules, the same advice for every user ---
INVEST_MAX_SHARE = 0.25         # invest at most 25 % of monthly salary
EF_MONTHLY_SHARE = 0.10         # put 10 % of salary into the emergency fund every month, no compromise
FLEX_MAX_SHARE = 0.15           # personal spending (parties, free spending) at most 15 %; unspent allowance builds up
NEEDS_TARGET_SHARE = 0.35       # food, rent, bills should be 35 %; if higher, bring it down over months
NEEDS_GLIDE_MONTHS = 6
SAFE_SAVE_SHARE = 0.80          # safe to save = 80 % of free cash flow
INVEST_SHARE = 0.70             # investable = 70 % of FCF
BEGINNER_INVEST_CAP = 0.20      # ... capped at 20 % of income for beginners
EF_MIN_MONTHS, EF_TARGET_MONTHS, EF_TARGET_MONTHS_IRREGULAR = 3, 6, 9
HIGH_INTEREST_RATE = 12.0       # % per year
HIKE_LIFESTYLE_SHARE, HIKE_EF_SHARE, HIKE_INS_SHARE = 0.30, 0.30, 0.10
RECOVERY_CUTS = [0.0, 0.2, 0.3, 0.4]
RECOVERY_MAX_MONTHS = 24
RECOVERY_CAPACITY_USE = 0.90
EMI_NEW_MAX_FCF_SHARE = 0.20
# adherence score
W_FLEX, W_TRANSFER, W_DISCIPLINE = 0.50, 0.40, 0.10
FOLLOWED_MIN, PARTLY_MIN = 90, 70
LARGE_DEBIT_ABS, LARGE_DEBIT_INCOME_SHARE = 10000, 0.25
REALISTIC_AFTER_MISSES = 2
REALISTIC_LIMIT_FACTOR = 0.90
CATCH_UP_MONTHS = 3

# ===================== Agent 3: Fraud & Trust ================================================
TRUST_VERDICTS = [(70, "likely_scam"), (40, "high_risk"), (15, "caution"), (0, "no_red_flags_found")]
GUARANTEED_RETURN_MAX_ANNUAL = 12.0     # % a year: a "guaranteed" return above this is a red flag
ANY_RETURN_MAX_ANNUAL = 24.0            # % a year: any promised return above this is a red flag
SPECULATIVE_CAP_SHARE = 0.05            # crypto/forex/trading: at most 5 % of one month's income, only when safe
# transaction scan
FRAUD_DUP_MIN = 500                     # duplicate charges below this are ignored
FRAUD_DUP_DAYS = 2
FRAUD_OUTLIER_MULT = 4.0                # debit > 4 x user's median debit ...
FRAUD_BIG_ABS, FRAUD_BIG_INCOME_SHARE = 10000, 0.25     # ... and above both of these
FRAUD_BURST_COUNT = 6                   # this many debits in one day
FRAUD_TEST_SMALL, FRAUD_TEST_BIG = 10, 2000              # tiny debit then a big one within 2 days
FRAUD_PASS_THROUGH_MIN, FRAUD_PASS_THROUGH_SHARE = 20000, 0.90
FRAUD_SKIP_CATS = {"rent", "loan_emi", "investment", "insurance", "savings_transfer", "salary"}
RISKY_MERCHANT_WORDS = ["casino", "rummy", "betting", "bet365", "lottery", "forex", "crypto", "binance", "wazirx",
                        "coindcx", "teen patti", "satta"]

# ===================== Agent 4: Life Event ===================================================
SALARY_CHANGE_PCT = 0.05                 # a change in monthly salary credits of 5 % or more is an event
SALARY_KNOWN_TOLERANCE = 0.02            # ... unless it matches the salary we already have
INCOME_GAP_AFTER_DAY = 10                # salary normally credited by this day of the month
EVENT_BIG_ABS, EVENT_BIG_INCOME_SHARE = 25000, 0.5
EVENT_MEDICAL_MONTH_ABS, EVENT_MEDICAL_INCOME_SHARE = 10000, 0.20
EVENT_KEYWORDS = {                       # type: (words, minimum amount)
    "education_fee": (["school fee", "tuition", "college fee", "university", "admission"], 10000),
    "wedding_spend": (["jewel", "wedding", "banquet", "caterer", "decorator", "mandap"], 15000),
    "big_trip": (["makemytrip", "goibibo", "cleartrip", "airlines", "indigo", "air india", "visa fee"], 20000),
    "big_purchase": (["showroom", "motors", "honda", "tvs", "hyundai", "maruti", "royal enfield", "builder", "stamp duty",
                      "registration fee", "croma", "reliance digital", "apple"], 25000),
}
JOB_LOSS_LEAN_CATS = {"groceries", "utilities", "rent", "insurance", "loan_emi", "family_transfer", "travel"}
