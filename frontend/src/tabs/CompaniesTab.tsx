import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { getJSON, postJSON, type Company } from '../api'
import { ResizableTable, type Col } from '../components/ResizableTable'
import { byText, fmt } from '../lib'

type SortKey = 'name' | 'ats' | 'total' | 'filtered' | 'seconds'
type CompanyCol = Col & { key: SortKey }
const COLUMNS: CompanyCol[] = [
  { key: 'name', label: 'Company', width: 320 },
  { key: 'ats', label: 'ATS', width: 180 },
  { key: 'total', label: 'Total jobs', width: 160 },
  { key: 'filtered', label: 'Post-filter jobs', width: 180 },
  { key: 'seconds', label: 'Time to pull', width: 150 },
]

function duration(seconds: number | null) {
  if (seconds === null) return '—'
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const whole = Math.round(seconds)
  return `${Math.floor(whole / 60)}m ${whole % 60}s`
}

type Props = {
  visible: boolean
  onChanged: () => void // the jobs on Home changed
}

export function CompaniesTab({ visible, onChanged }: Props) {
  const [companies, setCompanies] = useState<Company[]>([])
  const [loadFailed, setLoadFailed] = useState(false)
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'name', dir: 1 })
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [adding, setAdding] = useState(false)
  const [result, setResult] = useState({ text: '', failed: false })

  // re-read each time the tab is shown, so counts follow pulls and filter edits
  useEffect(() => {
    if (!visible) return
    let stale = false
    getJSON<Company[]>('/api/companies')
      .then((rows) => {
        if (stale) return
        setCompanies(rows)
        setLoadFailed(false)
      })
      .catch((err) => {
        console.error(err)
        if (!stale) setLoadFailed(true)
      })
    return () => {
      stale = true
    }
  }, [visible])

  const fail = (err: unknown) =>
    setResult({ text: err instanceof Error ? err.message : String(err), failed: true })

  async function add(e: FormEvent) {
    e.preventDefault()
    setAdding(true)
    setResult({ text: 'Finding the ATS and pulling jobs. This can take a few minutes.', failed: false })
    try {
      const res = await postJSON<{ message: string; companies: Company[] }>('/api/companies/add', {
        name,
        url,
      })
      setCompanies(res.companies)
      setResult({ text: res.message, failed: false })
      setName('')
      setUrl('')
      onChanged()
    } catch (err) {
      fail(err)
    } finally {
      setAdding(false)
    }
  }

  async function setEnabled(company: string, enabled: boolean) {
    try {
      setCompanies(await postJSON<Company[]>('/api/companies', { name: company, enabled }))
      setResult({ text: `${company} is ${enabled ? 'on' : 'off'}.`, failed: false })
      onChanged()
    } catch (err) {
      fail(err)
    }
  }

  function sortBy(key: SortKey) {
    // text: A to Z first; counts: most first. Click again to reverse.
    const first = key === 'name' || key === 'ats' ? 1 : -1
    setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : first }))
  }

  const term = search.trim().toLowerCase()
  const { key, dir } = sort
  const rows = companies
    .filter((c) => `${c.name} ${c.ats}`.toLowerCase().includes(term))
    .sort((a, b) => {
      const order =
        key === 'name' || key === 'ats'
          ? byText(a[key], b[key])
          : (a[key] ?? -1) - (b[key] ?? -1)
      return order * dir || byText(a.name, b.name)
    })

  return (
    <>
      <form className="add-form" onSubmit={add}>
        <h2>Add new company</h2>
        <div className="fields">
          <label>
            Company name
            <input value={name} onChange={(e) => setName(e.target.value)} required />
          </label>
          <label className="grow">
            Link to a job posting
            <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} required />
          </label>
        </div>
        <button type="submit" className="btn primary" disabled={adding}>
          {adding ? 'Adding…' : 'Add'}
        </button>
      </form>
      <p className={'add-result' + (result.failed ? ' error' : '')} aria-live="polite">
        {result.text}
      </p>

      <div className="toolbar">
        <input
          type="search"
          placeholder="Search companies"
          aria-label="Search companies"
          autoComplete="off"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <ResizableTable
        name="companies"
        columns={COLUMNS}
        headProps={(c) => ({
          'aria-sort': sort.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none',
        })}
        renderHead={(c) => (
          <button type="button" className="head-main" onClick={() => sortBy(c.key)}>
            <span className="head-label">{c.label}</span>
            <span className="head-sort">
              {sort.key === c.key ? (sort.dir === 1 ? '▲' : '▼') : ''}
            </span>
          </button>
        )}
      >
        {rows.length ? (
          rows.map((c) => (
            <tr key={c.name}>
              <td title={c.name}>
                <div className="cell-flex">
                  <span className="ell">{c.name}</span>
                  <input
                    type="checkbox"
                    role="switch"
                    className="switch"
                    aria-label={`Show ${c.name} jobs`}
                    checked={c.enabled}
                    onChange={(e) => setEnabled(c.name, e.target.checked)}
                  />
                </div>
              </td>
              <td>{c.ats}</td>
              <td>{fmt.format(c.total)}</td>
              <td>{fmt.format(c.filtered)}</td>
              <td>{duration(c.seconds)}</td>
            </tr>
          ))
        ) : (
          <tr>
            <td className="empty" colSpan={COLUMNS.length}>
              {loadFailed ? 'Could not load companies' : 'No companies'}
            </td>
          </tr>
        )}
      </ResizableTable>
      <div className="footer-row">
        <span className="status">{fmt.format(rows.length)} companies</span>
      </div>
    </>
  )
}
