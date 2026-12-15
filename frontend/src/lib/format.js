export function rupee(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '-'
  const v = Math.round(Number(n))
  return (v < 0 ? '-₹' : '₹') + Math.abs(v).toLocaleString('en-IN')
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function monthLabel(key) {
  if (!key) return ''
  const [y, m] = key.split('-')
  return `${MONTHS[Number(m) - 1]} ${y}`
}

export function dateLabel(iso) {
  if (!iso) return ''
  const [y, m, d] = iso.slice(0, 10).split('-')
  return `${Number(d)} ${MONTHS[Number(m) - 1]} ${y}`
}

export function when(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export const CATEGORY_LABELS = {
  salary: 'Salary',
  savings_transfer: 'Savings transfer',
  rent: 'Rent',
  investment: 'Investment',
  loan_emi: 'Loan EMI',
  insurance: 'Insurance',
  groceries: 'Groceries',
  food_outside: 'Eating out',
  entertainment: 'Entertainment',
  travel: 'Travel',
  medical: 'Medical',
  utilities: 'Bills and utilities',
  shopping: 'Shopping',
  family_transfer: 'Family',
  atm: 'Cash',
  other: 'Other',
  other_income: 'Other income',
}

export const VALUE_LABELS = {
  salaried: 'Salaried',
  business: 'Business',
  freelance: 'Freelance',
  student: 'Student',
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  fixed: 'Fixed',
  flexible: 'Flexible',
  sip: 'SIP',
  mutual_fund: 'Mutual fund',
  stocks: 'Stocks',
  fd: 'FD',
  rd: 'RD',
  ppf: 'PPF',
  nps: 'NPS',
  gold: 'Gold',
  other: 'Other',
  health: 'Health',
  term_life: 'Term life',
  vehicle: 'Vehicle',
  parents_health: 'Parents health',
  home: 'Home',
  monthly: 'Monthly',
  quarterly: 'Quarterly',
  yearly: 'Yearly',
  self: 'Self',
  salary_deduction: 'Salary deduction',
  both: 'Both',
  loan: 'Loan (interest on what is left)',
  emi: 'EMI (flat simple interest)',
  savings: 'Savings',
}

export const label = (c) => CATEGORY_LABELS[c] || VALUE_LABELS[c] || humanize(c)

export function humanize(key) {
  if (key === null || key === undefined) return ''
  const raw = String(key).trim()
  if (!raw) return ''
  if (VALUE_LABELS[raw]) return VALUE_LABELS[raw]
  const s = raw.replace(/_/g, ' ').trim()
  return s.charAt(0).toUpperCase() + s.slice(1)
}

const MONEY = /(amount|salary|income|total|emi|fund|price|saving|save|limit|cost|interest|target|premium|spend|cash|flow|payment|recovery|topup|budget|lifestyle|uncovered|capacity|balance|paid|remaining|delta|sip|cap$|debit|credit|invest|insured|step_up)/i
const NOT_MONEY = /(pct|percent|ratio|share|rate|months?|score|count|_id$|^id$|years?|day|week|streak|version|weight|risk|rows|tx_|transactions|decision)/i

export function formatValue(key, v) {
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  if (typeof v === 'number') {
    if (/pct|percent/i.test(key)) return `${Math.round(v * 10) / 10}%`
    if (/(ratio|share|rate)$/i.test(key) && Math.abs(v) <= 1.5) return `${Math.round(v * 1000) / 10}%`
    if (MONEY.test(key) && !NOT_MONEY.test(key)) return rupee(v)
    return Number.isInteger(v) ? String(v) : String(Math.round(v * 100) / 100)
  }
  return humanize(v)
}

export const monthNow = () => new Date().toISOString().slice(0, 7)
