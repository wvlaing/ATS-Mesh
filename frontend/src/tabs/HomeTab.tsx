import { useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react'
import type { UIEvent } from 'react'
import { createPortal } from 'react-dom'
import { getJSON, postJSON, type Job } from '../api'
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
    width: 130,
    firstDir: -1,
    sortLabels: ['Oldest to newest', 'Newest to oldest'],
    listDesc: true,
  },
]
// the button column: nothing to sort or filter, so it isn't one of COLUMNS
const ACTION: Col = { key: 'action', label: 'Action', width: 90 }
const TABLE_COLUMNS = [...COLUMNS, ACTION]
const isData = (c: Col): c is JobCol => c !== ACTION

// the table is paged by posted date: a page is a week of age (page 1 = last 7 days)
const PAGE_DAYS = 7
const PAGE_LABELS = ['Last 7 days', '8 to 14 days ago', '15 to 21 days ago', '22 to 28 days ago']
const DAY_MS = 86_400_000
// rows drawn at a time; more are added as you scroll (drawing thousands at once is slow)
const ROW_STEP = 200

/** Whole days between a YYYY-MM-DD date and today (local), or null if unreadable. */
function ageInDays(posted: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(posted)
  if (!m) return null
  const then = Date.UTC(+m[1], +m[2] - 1, +m[3])
  const now = new Date()
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((today - then) / DAY_MS)
}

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

export type HeaderSlots = {
  search: HTMLElement | null
  status: HTMLElement | null
  refresh: HTMLElement | null
}

type Props = {
  jobsVersion: number // bumped when an edit on another tab changes what passes
  visible: boolean
  slots: HeaderSlots // spots in the page header that this tab draws into
}

export function HomeTab({ jobsVersion, visible, slots }: Props) {
  const { status, running, lost, finished, refresh } = usePull()
  const [jobs, setJobs] = useState<Job[]>([])
  const [loadFailed, setLoadFailed] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<Partial<Record<JobKey, ColumnFilter>>>({})
  const [sort, setSort] = useState<Sort | null>(DEFAULT_SORT)
  const [page, setPage] = useState(0)
  const [shown, setShown] = useState(ROW_STEP)
  const [menu, setMenu] = useState<{ key: JobKey; top: number; left: number } | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])
  const [removed, setRemoved] = useState(0)

  // (re)read the jobs on load, after a pull finishes, and after a filter edit
  useEffect(() => {
    let stale = false
    getJSON<Job[]>('/api/jobs')
      .then((rows) => {
        if (stale) return
        setJobs(rows)
        setLoaded(true)
        setLoadFailed(false)
      })
      .catch((err) => {
        console.error(err)
        if (!stale) setLoadFailed(true)
      })
    return () => {
      stale = true
    }
  }, [finished, jobsVersion, removed])

  // lower-cased once per load, so typing in the search box stays quick
  const indexed = useMemo(
    () =>
      jobs.map((job) => {
        const k = Object.fromEntries(
          COLUMNS.map((c) => [c.key, cell(job, c.key).toLowerCase()]),
        ) as Record<JobKey, string>
        const age = ageInDays(job.posted)
        const pageNo = age === null ? -1 : Math.max(0, Math.floor(age / PAGE_DAYS))
        return { job, k, pageNo, all: Object.values(k).join('\n') }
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
        r.pageNo === page &&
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
  }, [indexed, filters, terms, sort, page])

  const hasFilters = terms.length > 0 || COLUMNS.some((c) => isFiltered(filters[c.key] ?? NO_FILTER))
  const menuValues = useMemo(
    () => (menu ? jobs.map((j) => cell(j, menu.key)) : []),
    [jobs, menu],
  )
  const menuCol = menu && COLUMNS.find((c) => c.key === menu.key)

  function showMore(e: UIEvent) {
    const box = e.target as HTMLElement
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 600
    if (nearBottom && shown < view.length) setShown(shown + ROW_STEP)
  }

  async function removeJob(job: Job) {
    try {
      await postJSON('/api/filters', {
        action: 'add',
        applies_to: job.company,
        type: 'exact',
        keyword: job.title,
      })
      setRemoved((n) => n + 1)
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err))
    }
  }

  function clearFilters() {
    setFilters({})
    setSearch('')
  }

  function toggleMenu(col: JobCol, th: HTMLElement) {
    if (menu?.key === col.key) return setMenu(null)
    const rect = th.getBoundingClientRect()
    setMenu({ key: col.key, top: rect.bottom, left: rect.left })
  }

  let statusText = ''
  if (lost) {
    statusText = 'Lost contact with the server'
  } else if (running) {
    statusText = status?.total
      ? `Pulling jobs ${status.done} of ${status.total}`
      : 'Pulling jobs...'
  } else if (loadFailed) {
    statusText = 'Could not load data'
  } else if (finished > 0 && status?.error) {
    statusText = 'Pull failed: ' + status.error
  } else if (status && status.last_new !== null) {
    statusText = `${fmt.format(status.last_new)} new`
    if (status.last_failed) statusText += `, ${status.last_failed} no response`
  }

  return (
    <>
      {visible &&
        slots.search &&
        createPortal(
          <>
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
          </>,
          slots.search,
        )}
      {visible &&
        slots.status &&
        createPortal(
          <span className="status" aria-live="polite">
            {statusText}
          </span>,
          slots.status,
        )}
      {visible &&
        slots.refresh &&
        createPortal(
          <>
            <span className="head-pager" title={PAGE_LABELS[page]}>
              <button
                type="button"
                aria-label="Newer jobs"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
              >
                {'◀'}
              </button>
              <span className="head-page-no">
                {page + 1}/{PAGE_LABELS.length}
              </span>
              <button
                type="button"
                aria-label="Older jobs"
                disabled={page === PAGE_LABELS.length - 1}
                onClick={() => setPage((p) => Math.min(PAGE_LABELS.length - 1, p + 1))}
              >
                {'▶'}
              </button>
            </span>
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
          </>,
          slots.refresh,
        )}

      {/* the table scrolls inside itself; this catches that without adding a box */}
      <div style={{ display: 'contents' }} onScrollCapture={showMore}>
        <ResizableTable
          name="jobs2"
          columns={TABLE_COLUMNS}
          headProps={(c) => !isData(c) ? {} : ({
            className: isFiltered(filters[c.key] ?? NO_FILTER) ? 'filtered' : undefined,
            'aria-sort':
              sort?.key === c.key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none',
          })}
          renderHead={(c) => !isData(c) ? <span className="head-main"><span className="head-label">{c.label}</span></span> : (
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
            view.slice(0, shown).map(({ job }, i) => {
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
                  <td>
                    <button
                      type="button"
                      className="remove"
                      title="Hide this title at this company"
                      onClick={() => removeJob(job)}
                    >
                      remove
                    </button>
                  </td>
                </tr>
              )
            })
          ) : (
            <tr>
              <td className="empty" colSpan={TABLE_COLUMNS.length}>
                {jobs.length
                  ? 'No rows match on this page'
                  : loadFailed
                    ? 'Could not load data'
                    : loaded
                      ? 'No roles yet. Press the refresh button to pull jobs.'
                      : 'Loading jobs...'}
              </td>
            </tr>
          )}
        </ResizableTable>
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
