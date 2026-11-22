import { useEffect, useMemo, useRef } from 'react'
import { createPortal } from 'react-dom'
import { fmt } from '../lib'

const MENU_LIMIT = 200 // values listed before "type to narrow"
const MENU_WIDTH = 272 // 17rem, as in index.css

export type Sort = { key: string; dir: 1 | -1 } // 1 ascending, -1 descending
export type ColumnFilter = { text: string; exclude: ReadonlySet<string> }

type Props = {
  colKey: string
  label: string
  sortLabels?: [string, string]
  listDesc?: boolean
  values: string[] // this column's value in every row
  filter: ColumnFilter
  sort: Sort | null
  defaultSort: Sort | null
  top: number
  left: number
  onSort: (sort: Sort | null) => void
  onFilter: (filter: ColumnFilter) => void
  onClose: () => void
}

/** Excel-style menu for one column: sort, then a search box that filters the
 *  table as you type, then a checklist of the values in the column. */
export function HeaderMenu({
  colKey,
  label,
  sortLabels = ['Sort A to Z', 'Sort Z to A'],
  listDesc = false,
  values,
  filter,
  sort,
  defaultSort,
  top,
  left,
  onSort,
  onFilter,
  onClose,
}: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const selectAllRef = useRef<HTMLInputElement>(null)

  // every distinct value in the column with how many rows have it
  const counts = useMemo(() => {
    const map = new Map<string, number>()
    for (const v of values) map.set(v, (map.get(v) ?? 0) + 1)
    return map
  }, [values])
  const all = useMemo(
    () =>
      [...counts.keys()].sort((a, b) =>
        listDesc ? b.localeCompare(a) : a.localeCompare(b, undefined, { sensitivity: 'base' }),
      ),
    [counts, listDesc],
  )

  const q = filter.text.toLowerCase()
  const listed = q ? all.filter((v) => v.toLowerCase().includes(q)) : all
  const off = listed.filter((v) => filter.exclude.has(v)).length

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = off > 0 && off < listed.length
    }
  }, [off, listed.length])

  useEffect(() => {
    const outside = (e: PointerEvent) => {
      const target = e.target
      if (!(target instanceof Element)) return
      // the header arrow toggles the menu itself
      if (!ref.current?.contains(target) && !target.closest('.head-menu')) onClose()
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    const scroll = (e: Event) => {
      if (!ref.current?.contains(e.target as Node)) onClose()
    }
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('keydown', escape, true)
    window.addEventListener('scroll', scroll, true)
    window.addEventListener('resize', onClose)
    return () => {
      document.removeEventListener('pointerdown', outside, true)
      document.removeEventListener('keydown', escape, true)
      window.removeEventListener('scroll', scroll, true)
      window.removeEventListener('resize', onClose)
    }
  }, [onClose])

  function setExcluded(values: string[], excluded: boolean) {
    const exclude = new Set(filter.exclude)
    for (const v of values) {
      if (excluded) exclude.add(v)
      else exclude.delete(v)
    }
    onFilter({ ...filter, exclude })
  }

  const sortItem = (text: string, dir: 1 | -1) => (
    <button
      type="button"
      className={'menu-item' + (sort?.key === colKey && sort.dir === dir ? ' on' : '')}
      onClick={() => {
        onSort({ key: colKey, dir })
        onClose()
      }}
    >
      {text}
    </button>
  )

  return createPortal(
    <div
      ref={ref}
      className="menu"
      role="dialog"
      aria-label={label + ' filter and sort'}
      style={{ top, left: Math.max(4, Math.min(left, window.innerWidth - MENU_WIDTH - 4)) }}
    >
      {sortItem(sortLabels[0], 1)}
      {sortItem(sortLabels[1], -1)}
      <button
        type="button"
        className="menu-item"
        onClick={() => {
          onSort(defaultSort)
          onClose()
        }}
      >
        Reset sort
      </button>
      <hr />
      <input
        type="search"
        className="menu-search"
        placeholder="Search"
        aria-label={'Filter ' + label}
        autoComplete="off"
        autoFocus
        value={filter.text}
        onChange={(e) => onFilter({ ...filter, text: e.target.value })}
      />
      <label className="menu-row">
        <input
          ref={selectAllRef}
          type="checkbox"
          checked={listed.length > 0 && off === 0}
          disabled={listed.length === 0}
          onChange={(e) => setExcluded(listed, !e.target.checked)}
        />
        <span className="menu-text">(Select all)</span>
      </label>
      <div className="menu-list">
        {listed.slice(0, MENU_LIMIT).map((v) => (
          <label key={v} className="menu-row">
            <input
              type="checkbox"
              checked={!filter.exclude.has(v)}
              onChange={(e) => setExcluded([v], !e.target.checked)}
            />
            <span className="menu-text">{v || '(Blanks)'}</span>
            <span className="menu-count">{fmt.format(counts.get(v) ?? 0)}</span>
          </label>
        ))}
      </div>
      {(listed.length === 0 || listed.length > MENU_LIMIT) && (
        <p className="menu-note">
          {listed.length === 0
            ? 'No matches'
            : `Showing ${MENU_LIMIT} of ${fmt.format(listed.length)}. Type to narrow.`}
        </p>
      )}
      <hr />
      <button
        type="button"
        className="menu-item"
        onClick={() => {
          onFilter({ text: '', exclude: new Set() })
          onClose()
        }}
      >
        Clear filter
      </button>
    </div>,
    document.body,
  )
}
