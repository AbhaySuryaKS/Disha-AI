from __future__ import annotations

from .db import Repo

SEED = [
    ("emergency-fund", "Emergency fund", "emergency fund buffer savings months expenses job loss liquid",
     "An emergency fund is money kept only for shocks such as job loss, a medical bill or an urgent repair. A common target is six months of fixed costs and EMIs; people with irregular income aim for more, and three months is the bare minimum. Keep it in a savings account, a sweep-in FD or a liquid fund so it can be reached in a day, and do not invest it in stocks."),
    ("sip", "SIP (systematic investment plan)", "sip mutual fund monthly invest rupee cost averaging",
     "A SIP invests a fixed amount in a mutual fund on a fixed date every month. Because you buy on every date, you buy more units when prices are low and fewer when they are high, which smooths the average cost. A SIP is a way of paying, not a product: returns depend on the fund you choose, and equity funds can fall in value in the short term. Start only after an emergency fund and without high-interest debt."),
    ("mutual-fund", "Mutual fund and NAV", "mutual fund nav units expense ratio index fund debt equity",
     "A mutual fund pools money from many investors and a fund manager invests it in shares, bonds or both. The price of one unit is the NAV, which is the fund's total value divided by its units. An expense ratio is the yearly fee taken from the fund, and lower is better for similar funds. Index funds copy a market index and usually cost less than actively managed funds. Funds are market-linked, so returns are not guaranteed."),
    ("fd-vs-rd", "Fixed deposit and recurring deposit", "fd fixed deposit rd recurring deposit interest bank safe",
     "A fixed deposit locks a lump sum for a chosen period at an interest rate fixed on the day you open it. A recurring deposit does the same for a fixed monthly amount, so it suits people who save from salary. Both are low risk and predictable, and the interest is taxable. Breaking early usually costs a penalty. They suit goals within a few years, while long goals usually need growth assets as well."),
    ("emi", "How an EMI works", "emi loan interest principal tenure reducing balance prepay no cost emi",
     "An EMI is a fixed monthly payment made of interest and principal. Early EMIs are mostly interest and later ones mostly principal. A longer tenure lowers the EMI but raises the total interest. Interest is charged on the reducing balance, so prepaying early saves the most. A no-cost EMI usually hides the interest in the price or a processing fee, so compare the total you pay with the cash price. A common safe limit is keeping all EMIs under about 40 percent of income."),
    ("credit-score", "Credit score", "credit score cibil loan card utilisation repayment history",
     "A credit score summarises how reliably you repay. The biggest factors are paying every due date, using only a small part of your credit card limit, having a mix of credit and not applying for many loans in a short time. Paying only the minimum due keeps you in expensive debt. A thin history, such as for a new earner, lowers the score even when you have never missed a payment."),
    ("term-health-insurance", "Term and health insurance", "insurance term life health cover premium family floater claim",
     "Health insurance pays hospital bills so one illness does not drain your savings, and it is worth having even when your employer gives cover because that cover ends with the job. Term life insurance pays your family a lump sum if you die and matters when someone depends on your income. Pure term plans cost far less than plans that mix insurance with investing. Read the waiting periods, exclusions and room-rent limits before buying."),
    ("inflation", "Inflation", "inflation prices purchasing power real return",
     "Inflation is the general rise in prices over time, so the same rupee buys less each year. A return is only real if it is higher than inflation. Money kept idle in a low-interest account slowly loses buying power, which is why long-term goals need some growth assets while short-term money stays safe and liquid."),
    ("compounding", "Compounding", "compounding compound interest time start early",
     "Compounding means earning returns on your earlier returns. The effect is small in the first years and large later, so starting early with a small amount often beats starting late with a large one. Regular investing for a long time matters more than choosing the perfect moment."),
    ("fixed-vs-flexible", "Fixed and flexible spending", "budget fixed flexible expenses needs wants savings rate 50 30 20",
     "Fixed spending is what you must pay every month, such as rent, groceries, bills, insurance and EMIs. Flexible spending is what you choose, such as eating out, shopping, trips and subscriptions. When money is tight only flexible spending can be cut quickly, so DISHA sets limits on flexible categories. A simple rule of thumb splits income about 50 percent needs, 30 percent wants and 20 percent savings, but your own numbers matter more."),
    ("free-cash-flow", "Free cash flow and safe to save", "free cash flow safe to save income minus expenses surplus",
     "Free cash flow is what is left after fixed costs, EMIs and your usual flexible spending. DISHA treats about 80 percent of it as safe to save so that a normal month with a few extra expenses does not push you into the red. The rest stays as a cushion."),
    ("scam-red-flags", "Red flags of investment scams", "scam fraud ponzi guaranteed returns telegram whatsapp crypto referral urgency",
     "Be careful when a scheme guarantees high returns, promises daily or weekly income, pushes you to decide today, pays you for bringing in friends, asks you to deposit into a personal account or runs only through WhatsApp or Telegram groups. No genuine investment can guarantee high returns. Check whether the seller is registered with the regulator for that product, and use the regulator's own website to confirm it, not a link sent to you."),
    ("upi-safety", "UPI and payment safety", "upi pin qr collect request refund scam otp screen share",
     "You never enter your UPI PIN to receive money. A collect request or a QR code you are told to scan for a refund is a trick. Never share an OTP or PIN, never install a screen-sharing app for a stranger who calls as support, and report a fraudulent payment through your bank and the cybercrime helpline as soon as possible, because early reports have the best chance."),
    ("debt-payoff", "Paying off debt", "debt credit card loan avalanche snowball interest high interest prepay",
     "Clear high-interest debt, such as credit card dues and small personal loans, before investing for returns, because the interest you avoid is a certain return. The avalanche method pays the highest-rate debt first and costs the least interest. The snowball method pays the smallest balance first and can keep you motivated. Always pay at least the minimum on every loan."),
    ("retirement", "PPF, EPF and NPS", "ppf epf nps retirement pension provident fund long term",
     "PPF, EPF and NPS are long-term retirement-oriented schemes. They lock money for many years, which suits long goals but not an emergency fund. EPF comes through an employer, PPF is a government-backed small savings scheme with a long lock-in, and NPS invests in a mix of assets chosen by you until retirement. Rates and tax rules change, so check the current rules on the official scheme pages."),
    ("tax-basics", "Saving tax", "tax saving 80c old regime new regime deduction elss",
     "What you can deduct depends on whether you file under the old or new tax regime, and the limits change in the Budget. Under the old regime several investments and premiums reduce taxable income, while the new regime has lower rates and fewer deductions. Do not buy a product only to save tax. Compare both regimes for your income on the Income Tax Department website or with a tax professional."),
    ("net-worth", "Net worth", "net worth assets liabilities savings investments loans",
     "Net worth is what you own minus what you owe. Savings, investments and an emergency fund are assets, and loans and card dues are liabilities. Watching it rise month by month is a better sign of progress than the balance in one account."),
    ("first-salary", "Your first salary", "first job salary new earner fresher start steps",
     "With a first salary, the usual order is to cover fixed costs, build an emergency fund of at least three months, get health insurance, clear any high-interest dues and only then start a small SIP. Increase the SIP whenever your pay rises instead of letting lifestyle take all of the raise."),
]


def seed_knowledge(repo: Repo) -> int:
    repo.upsert_chunks([{"slug": s, "title": t, "tags": tags, "body": b, "source": "DISHA education notes"} for s, t, tags, b in SEED])
    return len(SEED)


def make_embedder():
    import os
    if not os.getenv("OPENAI_API_KEY"):
        return None
    try:
        from langchain_openai import OpenAIEmbeddings
    except ImportError:
        return None
    return OpenAIEmbeddings(model=os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"))


def embed_missing(repo: Repo, embedder) -> int:
    rows = repo.chunks_without_embedding()
    if not rows or embedder is None:
        return 0
    vecs = embedder.embed_documents([f"{r['title']}. {r['body']}" for r in rows])
    for r, v in zip(rows, vecs):
        repo.set_chunk_embedding(r["slug"], v)
    return len(rows)


def make_retriever(repo: Repo, embedder=None):
    def retrieve(query: str, k: int = 2) -> list[dict]:
        vec = None
        if embedder is not None and repo.has_vector:
            try:
                vec = embedder.embed_query(query)
            except Exception:
                vec = None
        return repo.search_chunks(query, k, vec)
    return retrieve
