import { useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { getJSON, postJSON, type FilterRow, type FiltersResponse } from '../api'
import { CompanyCombo } from '../components/CompanyCombo'
import { ResizableTable, type Col } from '../components/ResizableTable'
import { byText, fmt } from '../lib'

const ALL = 'All Companies'
const SECTIONS = [
  ['title', 'Titles'],
  ['location', 'Locations'],
] as const

type SortKey = 'applies_to' | 'keyword'
type FilterCol = Col & { key: SortKey }
const COLUMNS: FilterCol[] = [
  { key: 'applies_to', label: 'Applies to', width: 260 },
  { key: 'keyword', label: 'Keyword', width: 700 },
]

type Section = { type: string; label: string; id: string; items: string[] }
type Group = { id: string; name: string; sections: Section[]; count: number }

// One line of the table: a company, a section (Titles / Locations) or one filter.
type TreeRow =
  | { kind: 'company'; id: string; name: string; count: number }
  | { kind: 'section'; id: string; label: string; count: number }
  | { kind: 'item'; appliesTo: string; type: string; keyword: string }

const companyId = (name: string) =>
  /^(global|all companies)$/i.test(name) ? 'all' : name.toLowerCase()

/** Server rows -> companies, each with only the sections that have entries
 *  (All Companies always has Titles and Locations so there is somewhere to add). */
function groupFilters(rows: FilterRow[], companies: string[]): Group[] {
  const entries = new Map<string, { name: string; types: Map<string, string[]> }>()
  const everyone = { name: ALL, types: new Map<string, string[]>() }
  entries.set('all', everyone)
  // every company gets a line, with or without filters
  for (const name of companies) {
    entries.set(companyId(name), { name, types: new Map<string, string[]>() })
  }
  for (const r of rows) {
    const id = companyId(r.applies_to)
    const entry = entries.get(id) ?? { name: r.applies_to, types: new Map<string, string[]>() }
    entries.set(id, entry)
    entry.types.set(r.type, [...(entry.types.get(r.type) ?? []), r.keyword])
  }
  for (const [type] of SECTIONS) if (!everyone.types.has(type)) everyone.types.set(type, [])

  return [...entries].map(([id, entry]) => {
    const sections = SECTIONS.filter(([type]) => entry.types.has(type)).map(([type, label]) => ({
      type,
      label,
      id: `sec:${id}|${type}`,
      items: [...(entry.types.get(type) ?? [])].sort((x, y) => byText(x.trim(), y.trim())),
    }))
    return { id, name: entry.name, sections, count: sections.reduce((n, s) => n + s.items.length, 0) }
  })
}

/** The rows the table shows right now: respects folding, the search box and the sort. */
function treeRows(
  rows: FilterRow[],
  names: string[],
  terms: string[],
  sort: { key: SortKey; dir: 1 | -1 },
  expanded: ReadonlySet<string>,
) {
  const groups = groupFilters(rows, names)
  const everyone = groups.filter((g) => g.id === 'all')
  const companies = groups
    .filter((g) => g.id !== 'all')
    .sort((a, b) =>
      sort.key === 'keyword'
        ? (a.count - b.count) * sort.dir || byText(a.name, b.name)
        : byText(a.name, b.name) * sort.dir,
    )
  const searching = terms.length > 0 // a search opens everything it finds
  const out: TreeRow[] = []
  let matches = 0
  for (const g of [...everyone, ...companies]) {
    const sections = g.sections
      .map((sec) => ({
        sec,
        items: searching
          ? sec.items.filter((w) =>
              terms.every((t) => `${g.name} ${sec.label} ${w}`.toLowerCase().includes(t)),
            )
          : sec.items,
      }))
      .filter(({ items }) => !searching || items.length)
    const nameMatches = terms.every((t) => g.name.toLowerCase().includes(t))
    if (searching && !sections.length && !nameMatches) continue
    const count = sections.reduce((n, s) => n + s.items.length, 0)
    matches += count
    out.push({ kind: 'company', id: 'co:' + g.id, name: g.name, count })
    if (!searching && !expanded.has('co:' + g.id)) continue
    for (const { sec, items } of sections) {
      out.push({ kind: 'section', id: sec.id, label: sec.label, count: items.length })
      if (!searching && !expanded.has(sec.id)) continue
      for (const keyword of items) out.push({ kind: 'item', appliesTo: g.name, type: sec.type, keyword })
    }
  }
  return { rows: out, matches }
}

type Props = {
  visible: boolean
  onChanged: () => void // an edit changed which jobs pass the filters
}

export function FiltersTab({ visible, onChanged }: Props) {
  const [data, setData] = useState<FiltersResponse | null>(null)
  const [message, setMessage] = useState('') // what the last edit did, shown where the count is
  const [loadFailed, setLoadFailed] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'applies_to', dir: 1 })
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set())
  const [editing, setEditing] = useState(false) // shows the delete buttons
  const [adding, setAdding] = useState(false) // shows the add fields
  const [appliesTo, setAppliesTo] = useState('')
  const [type, setType] = useState('title')
  const [keyword, setKeyword] = useState('')
  const keywordRef = useRef<HTMLInputElement>(null)

  // re-read each time the tab is shown, so edits to filters.json show
  useEffect(() => {
    if (!visible) return
    let stale = false
    getJSON<FiltersResponse>('/api/filters')
      .then((d) => {
        if (stale) return
        setData(d)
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

  useEffect(() => {
    if (adding) keywordRef.current?.focus()
  }, [adding])

  const deferredSearch = useDeferredValue(search)
  const terms = useMemo(
    () => deferredSearch.toLowerCase().split(/\s+/).filter(Boolean),
    [deferredSearch],
  )
  const tree = useMemo(
    () => treeRows(data?.rows ?? [], data?.companies ?? [], terms, sort, expanded),
    [data, terms, sort, expanded],
  )

  function toggle(id: string) {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }

  function sortBy(key: SortKey) {
    // names: A to Z first; filter counts: most to least first. Click again to reverse.
    setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: key === 'keyword' ? -1 : 1 }))
    setMessage('')
  }

  async function editFilter(action: 'add' | 'delete', row: FilterRow): Promise<boolean> {
    try {
      const next = await postJSON<FiltersResponse>('/api/filters', { action, ...row })
      if (action === 'add') {
        // open what was just added so it is visible
        const id = companyId(row.applies_to)
        setExpanded((prev) => new Set(prev).add('co:' + id).add(`sec:${id}|${row.type}`))
      }
      setData(next)
      setError('')
      setMessage(
        `${action === 'add' ? 'Added' : 'Deleted'} filter for ${row.applies_to}. ` +
          `${fmt.format(next.kept ?? 0)} roles now pass the filters.`,
      )
      onChanged()
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
      return false
    }
  }

  async function setEnabled(name: string, enabled: boolean) {
    try {
      const next = await postJSON<FiltersResponse>('/api/companies', { name, enabled })
      setData(next)
      setError('')
      setMessage(
        `${name} is ${enabled ? 'on' : 'off'}. ` +
          `${fmt.format(next.kept ?? 0)} roles now pass the filters.`,
      )
      onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault()
    if (await editFilter('add', { applies_to: appliesTo.trim(), type, keyword })) {
      setKeyword('')
      setAdding(false)
    } else {
      keywordRef.current?.focus() // the error is shown above; fix it and Save again
    }
  }

  function openAddBar(open: boolean) {
    setAdding(open)
    setError('')
  }

  const total = data?.rows.length ?? 0
  const configured = new Set(data?.configured.map(companyId))
  const disabled = new Set(data?.disabled.map(companyId))
  const statusText = loadFailed
    ? 'Could not load filters'
    : message ||
      (terms.length
        ? `${fmt.format(tree.matches)} of ${fmt.format(total)} filters`
        : `${fmt.format(total)} filters`)
  const open = (id: string) => terms.length > 0 || expanded.has(id)

  const fold = (id: string, text: string) => (
    <button type="button" className="fold" aria-expanded={open(id)}>
      <span className="arrow">{open(id) ? '▾' : '▸'}</span>
      <span className="ell">{text}</span>
    </button>
  )

  return (
    <>
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search filters"
          aria-label="Search filters"
          autoComplete="off"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setMessage('')
          }}
        />
      </div>

      <ResizableTable
        name="filters2"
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
        {tree.rows.length ? (
          tree.rows.map((row) => {
            if (row.kind === 'company') {
              return (
                <tr key={row.id} className="group-row level-0" onClick={() => toggle(row.id)}>
                  <td title={row.name}>
                    <div className="cell-flex">
                      {fold(row.id, row.name)}
                      {configured.has(companyId(row.name)) && (
                        <input
                          type="checkbox"
                          role="switch"
                          className="switch"
                          aria-label={`Show ${row.name} jobs`}
                          checked={!disabled.has(companyId(row.name))}
                          onClick={(e) => e.stopPropagation()} // don't fold the row too
                          onChange={(e) => setEnabled(row.name, e.target.checked)}
                        />
                      )}
                    </div>
                  </td>
                  <td className="muted">{row.count === 1 ? '1 filter' : `${row.count} filters`}</td>
                </tr>
              )
            }
            if (row.kind === 'section') {
              const text = `${row.label} (${row.count})`
              return (
                <tr key={row.id} className="group-row level-1" onClick={() => toggle(row.id)}>
                  <td className="indent" />
                  <td className="section" title={text}>
                    {fold(row.id, text)}
                  </td>
                </tr>
              )
            }
            // quote words with leading or trailing spaces so the space is visible
            const text = row.keyword === row.keyword.trim() ? row.keyword : `"${row.keyword}"`
            return (
              <tr key={`${row.appliesTo}|${row.type}|${row.keyword}`}>
                <td className="indent" />
                <td title={text}>
                  <div className="cell-flex item">
                    <span className="ell">{text}</span>
                    {editing && (
                      <button
                        type="button"
                        className="del"
                        title="Delete this filter"
                        aria-label={`Delete filter ${text}`}
                        onClick={() =>
                          editFilter('delete', {
                            applies_to: row.appliesTo,
                            type: row.type,
                            keyword: row.keyword,
                          })
                        }
                      >
                        {'✕'}
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            )
          })
        ) : (
          <tr>
            <td className="empty" colSpan={COLUMNS.length}>
              {total ? 'No rows match' : 'No filters yet'}
            </td>
          </tr>
        )}
      </ResizableTable>

      <p className="error" role="alert" hidden={!error}>
        {error}
      </p>
      {/* One bar under the table. Idle: count on the left, Edit and Add new on the right.
          Adding: the fields appear and Save and Cancel take the place of those buttons. */}
      <form
        className="footer-row filter-bar"
        onSubmit={save}
        onKeyDown={(e) => {
          if (e.key === 'Escape') openAddBar(false)
        }}
      >
        <span className="status" aria-live="polite" hidden={adding}>
          {statusText}
        </span>

        <div className="fields" hidden={!adding}>
          <CompanyCombo
            value={appliesTo}
            onChange={setAppliesTo}
            names={[ALL, ...(data?.companies ?? [])]}
            onPick={() => keywordRef.current?.focus()}
          />
          <label>
            Type
            <select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="title">Title</option>
              <option value="location">Location</option>
            </select>
          </label>
          <label className="grow">
            Keyword
            <input
              ref={keywordRef}
              autoComplete="off"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
          </label>
        </div>

        <div className="actions" hidden={adding}>
          <button
            type="button"
            className={'btn' + (editing ? ' on' : '')}
            onClick={() => setEditing((on) => !on)}
          >
            {editing ? 'Done' : 'Edit'}
          </button>
          <button type="button" className="btn primary" onClick={() => openAddBar(true)}>
            Add new
          </button>
        </div>
        <div className="actions" hidden={!adding}>
          <button type="submit" className="btn primary">
            Save
          </button>
          <button type="button" className="btn" onClick={() => openAddBar(false)}>
            Cancel
          </button>
        </div>
      </form>
    </>
  )
}
