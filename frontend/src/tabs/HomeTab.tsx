import { useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react'
import { getJSON, type Job } from '../api'
import { HeaderMenu, type ColumnFilter, type Sort } from '../components/HeaderMenu'
import { ResizableTable, type Col } from '../components/ResizableTable'
import { fmt, safeUrl } from '../lib'
import { usePull } from '../usePull'

type JobKey = 'ats' | 'company' | 'title' | 'location' | 'work_mode' | 'posted'
type JobCol = Col & {
  key: JobKey
  firstDir?: 1 | -1 // direction of the first click on the header
  sortLabels?: [string, string]
  listDesc?: boolean
}

const COLUMNS: JobCol[] = [
  { key: 'ats', label: 'ATS', width: 40 },
  { key: 'company', label: 'Company', width: 170 },
  { key: 'title', label: 'Title', width: 430 },
  { key: 'location', label: 'Location', width: 300 },
  { key: 'work_mode', label: 'Workplace', width: 110 },
  {
    key: 'posted',
    label: 'Posted',
    width: 60,
    firstDir: -1,
    sortLabels: ['Oldest to newest', 'Newest to oldest'],
    listDesc: true,
  },
]

const DEFAULT_SORT: Sort = { key: 'posted', dir: -1 }
const NO_FILTER: ColumnFilter = { text: '', exclude: new Set() }

const cell = (job: Job, key: JobKey) => String(job[key] ?? '')
const isFiltered = (f: ColumnFilter) => Boolean(f.text || f.exclude.size)

function AtsLogo({ ats }: { ats: string }) {
  const [failed, setFailed] = useState('')
  if (failed === ats) return <>{ats}</>
  return (
    <img
      className="ats-logo"
      src={`/ats_logos/${ats}.png`}
      alt={ats}
      onError={() => setFailed(ats)}
    />
  )
}

type Props = {
  jobsVersion: number // bumped when an edit on the Filters tab changes what passes
  visible: boolean
}

export function HomeTab({ jobsVersion, visible }: Props) {
  const { status, running, lost, finished, refresh } = usePull()
  const [jobs, setJobs] = useState<Job[]>([])
  const [loadFailed, setLoadFailed] = useState(false)
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<Partial<Record<JobKey, ColumnFilter>>>({})
  const [sort, setSort] = useState<Sort | null>(DEFAULT_SORT)
  const [menu, setMenu] = useState<{ key: JobKey; top: number; left: number } | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])

  // (re)read the jobs on load, after a pull finishes, and after a filter edit
  useEffect(() => {
    let stale = false
    getJSON<Job[]>('/api/jobs')
      .then((rows) => {
        if (stale) return
        setJobs(rows)
        setLoadFailed(false)
      })
      .catch((err) => {
        console.error(err)
        if (!stale) setLoadFailed(true)
      })
    return () => {
      stale = true
    }
  }, [finished, jobsVersion])

  // lower-cased once per load, so typing in the search box stays quick
  const indexed = useMemo(
    () =>
      jobs.map((job) => {
        const k = Object.fromEntries(
          COLUMNS.map((c) => [c.key, cell(job, c.key).toLowerCase()]),
        ) as Record<JobKey, string>
        return { job, k, all: Object.values(k).join('\n') }
      }),
    [jobs],
  )

  const deferredSearch = useDeferredValue(search)
  const terms = useMemo(
    () => deferredSearch.toLowerCase().split(/\s+/).filter(Boolean),
    [deferredSearch],
  )

  const view = useMemo(() => {
    const active = COLUMNS.flatMap((c) => {
      const f = filters[c.key] ?? NO_FILTER
      return isFiltered(f) ? [{ key: c.key, text: f.text.toLowerCase(), exclude: f.exclude }] : []
    })
    const rows = indexed.filter(
      (r) =>
        terms.every((t) => r.all.includes(t)) &&
        active.every((f) => r.k[f.key].includes(f.text) && !f.exclude.has(cell(r.job, f.key))),
    )
    if (sort) {
      const key = sort.key as JobKey
      // Array.sort is stable, so ties keep the order the server sent
      rows.sort((a, b) => {
        const x = a.k[key]
        const y = b.k[key]
        if (!x !== !y) return x ? -1 : 1 // blanks sink, whichever way we sort
        return x < y ? -sort.dir : x > y ? sort.dir : 0
      })
    }
    return rows
  }, [indexed, filters, terms, sort])

  const hasFilters = terms.length > 0 || COLUMNS.some((c) => isFiltered(filters[c.key] ?? NO_FILTER))
  const menuValues = useMemo(
    () => (menu ? jobs.map((j) => cell(j, menu.key)) : []),
    [jobs, menu],
  )
  const menuCol = menu && COLUMNS.find((c) => c.key === menu.key)

  function clearFilters() {
    setFilters({})
    setSearch('')
  }

  function toggleMenu(col: JobCol, th: HTMLElement) {
    if (menu?.key === col.key) return setMenu(null)
    const rect = th.getBoundingClientRect()
    setMenu({ key: col.key, top: rect.bottom, left: rect.left })
  }

  let statusText: string
  if (lost) {
    statusText = 'Lost contact with the server'
  } else if (running) {
    statusText = status?.total
      ? `Pulling jobs... ${status.done} of ${status.total} companies`
      : 'Pulling jobs...'
  } else if (loadFailed) {
    statusText = 'Could not load data'
  } else if (finished > 0 && status?.error) {
    statusText = 'Pull failed: ' + status.error
  } else {
    statusText =
      view.length === jobs.length
        ? `${fmt.format(jobs.length)} roles`
        : `${fmt.format(view.length)} of ${fmt.format(jobs.length)} roles`
    if (finished > 0 && status && status.last_new !== null) {
      statusText += `. Pulled at ${status.last_run}: ${fmt.format(status.last_new)} new`
      if (status.last_failed) statusText += `, ${status.last_failed} companies did not answer`
    }
  }

  return (
    <>
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search all columns"
          aria-label="Search roles"
          autoComplete="off"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <button type="button" className="btn" hidden={!hasFilters} onClick={clearFilters}>
          Clear filters
        </button>
        <button
          type="button"
          className="btn refresh"
          aria-label="Pull new jobs"
          title="Pull new jobs"
          disabled={running}
          onClick={refresh}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8" />
            <path d="M21 3v5h-5" />
          </svg>
        </button>
      </div>

      <ResizableTable
        name="jobs"
        columns={COLUMNS}
        headProps={(c) => ({
          className: isFiltered(filters[c.key] ?? NO_FILTER) ? 'filtered' : undefined,
          'aria-sort':
            sort?.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none',
        })}
        renderHead={(c) => (
          <>
            {/* clicking the name sorts (A to Z, then Z to A); the arrow opens the menu */}
            <button
              type="button"
              className="head-main"
              onClick={() =>
                setSort({
                  key: c.key,
                  dir: sort?.key === c.key ? (sort.dir === 1 ? -1 : 1) : (c.firstDir ?? 1),
                })
              }
            >
              <span className="head-label">{c.label}</span>
              <span className="head-sort">
                {sort?.key === c.key ? (sort.dir === 1 ? '▲' : '▼') : ''}
              </span>
            </button>
            <button
              type="button"
              className="head-menu"
              aria-label={`Filter and sort ${c.label}`}
              onClick={(e) => toggleMenu(c, e.currentTarget.closest('th') as HTMLElement)}
            >
              {'▾'}
            </button>
          </>
        )}
      >
        {view.length ? (
          view.map(({ job }, i) => {
            const href = safeUrl(job.url)
            return (
              <tr key={i}>
                <td className="ats-cell" title={job.ats}><AtsLogo ats={job.ats} /></td>
                <td title={job.company}>{job.company}</td>
                <td title={job.title}>
                  {href ? (
                    <a href={href} target="_blank" rel="noopener noreferrer">
                      {job.title}
                    </a>
                  ) : (
                    job.title
                  )}
                </td>
                <td title={job.location}>{job.location}</td>
                <td title={job.work_mode ?? ''}>{job.work_mode}</td>
                <td title={job.posted}>{job.posted}</td>
              </tr>
            )
          })
        ) : (
          <tr>
            <td className="empty" colSpan={COLUMNS.length}>
              {jobs.length ? 'No rows match' : 'No roles yet. Press the refresh button to pull jobs.'}
            </td>
          </tr>
        )}
      </ResizableTable>

      <div className="footer-row">
        <span className="status" aria-live="polite">
          {statusText}
        </span>
      </div>

      {visible && menu && menuCol && (
        <HeaderMenu
          key={menu.key}
          colKey={menuCol.key}
          label={menuCol.label}
          sortLabels={menuCol.sortLabels}
          listDesc={menuCol.listDesc}
          values={menuValues}
          filter={filters[menuCol.key] ?? NO_FILTER}
          sort={sort}
          defaultSort={DEFAULT_SORT}
          top={menu.top}
          left={menu.left}
          onSort={setSort}
          onFilter={(f) => setFilters((all) => ({ ...all, [menuCol.key]: f }))}
          onClose={closeMenu}
        />
      )}
    </>
  )
}
