const BASE = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const TOKEN_KEY = 'disha-token'

export function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) } catch { return null }
}

export function setToken(t) {
  try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY) } catch {}
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

function detailText(d) {
  if (!d) return null
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => `${(x.loc || []).slice(1).join('.')}: ${x.msg}`).join('; ')
  return JSON.stringify(d)
}

async function call(method, path, body) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(`${BASE}${path}`, { method, headers, body: payload })
  } catch {
    throw new ApiError('Cannot reach the DISHA server. Check that the backend is running.', 0)
  }
  const data = await res.json().catch(() => null)
  if (res.status === 401 && token && !path.startsWith('/auth/')) {
    setToken(null)
    if (typeof window !== 'undefined') window.location.href = '/login'
  }
  if (!res.ok) throw new ApiError(detailText(data?.detail) || `Request failed (${res.status})`, res.status)
  return data
}

export const CHANGED = 'disha:changed'
const mutate = (m) => async (p, b) => {
  const r = await call(m, p, b)
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(CHANGED))
  return r
}

export const api = {
  get: (p) => call('GET', p),
  post: (p, b) => mutate('POST')(p, b ?? {}),
  put: mutate('PUT'),
  del: mutate('DELETE'),
}

export function statementForm(userId, form, files) {
  const fd = new FormData()
  fd.append('user_id', userId)
  fd.append('form', JSON.stringify(form))
  files.forEach((f) => fd.append('files', f))
  return fd
}
