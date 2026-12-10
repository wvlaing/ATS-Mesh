// Shapes of what backend/web/server.py sends.

export type Job = {
  ats: string
  company: string
  title: string
  url: string | null
  location: string
  work_mode: string | null
  posted: string
}

export type Status = {
  running: boolean
  done: number
  total: number
  error: string | null
  last_run: string | null
  last_new: number | null
  last_failed: number
}

export type FilterRow = { applies_to: string; type: string; keyword: string }

export type FiltersResponse = {
  rows: FilterRow[]
  companies: string[]
  kept?: number // only after an edit: how many jobs pass the filters now
}

export type Company = {
  name: string
  ats: string
  total: number // jobs saved
  filtered: number // jobs that pass cleanup and your filters
  enabled: boolean // false = hidden from Home
  seconds: number | null // how long its last pull took, null = not timed yet
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, options)
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    /* no JSON body */
  }
  if (!res.ok) {
    const message = (body as { error?: string } | null)?.error
    throw new Error(message || 'HTTP ' + res.status)
  }
  return body as T
}

export const getJSON = <T>(url: string) => request<T>(url)

export const postJSON = <T>(url: string, data?: object) =>
  request<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data ?? {}),
  })
