import { useEffect, useRef, useState } from 'react'
import type { PointerEvent, ReactNode } from 'react'

const MIN_WIDTH = 50 // narrowest a column can be dragged

export type Col = { key: string; label: string; width: number }

type HeadProps = {
  className?: string
  'aria-sort'?: 'ascending' | 'descending' | 'none'
}

type Props<C extends Col> = {
  name: string // widths are remembered per table under this name
  columns: C[]
  renderHead: (col: C) => ReactNode
  headProps?: (col: C) => HeadProps
  children: ReactNode // the <tr>s
}

function loadWidths(name: string, columns: Col[]): Record<string, number> {
  let saved: Record<string, unknown> = {}
  try {
    saved = JSON.parse(localStorage.getItem('ats_mesh:widths:' + name) ?? '{}') ?? {}
  } catch {
    /* storage unavailable or corrupt: use defaults */
  }
  return Object.fromEntries(
    columns.map((c) => {
      const w = saved[c.key]
      return [c.key, typeof w === 'number' && Number.isFinite(w) ? Math.max(MIN_WIDTH, w) : c.width]
    }),
  )
}

function saveWidths(name: string, widths: Record<string, number>) {
  try {
    localStorage.setItem('ats_mesh:widths:' + name, JSON.stringify(widths))
  } catch {
    /* not worth failing over */
  }
}

/** An Excel-like frame: drag the edge of a header to resize its column. Column
 *  widths are what you dragged them to, except the last column, which stretches so
 *  the table always fills its frame. Widening a column beyond that scrolls sideways
 *  instead of squeezing the rest. */
export function ResizableTable<C extends Col>({
  name,
  columns,
  renderHead,
  headProps,
  children,
}: Props<C>) {
  const [widths, setWidths] = useState(() => loadWidths(name, columns))
  const [available, setAvailable] = useState(0)
  const [dragging, setDragging] = useState<string | null>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const drag = useRef<{ key: string; startX: number; startWidth: number } | null>(null)

  // the frame's width, redone whenever it changes
  useEffect(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const observer = new ResizeObserver(() => {
      if (wrap.clientWidth) setAvailable(wrap.clientWidth) // 0 while the tab is hidden
    })
    observer.observe(wrap)
    return () => observer.disconnect()
  }, [])

  const last = columns[columns.length - 1].key
  const others = columns.slice(0, -1).reduce((sum, c) => sum + widths[c.key], 0)
  const lastWidth = Math.max(widths[last], available - others)

  function startDrag(e: PointerEvent<HTMLSpanElement>, key: string) {
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    const th = e.currentTarget.parentElement as HTMLElement
    // measured as shown, not as stored
    drag.current = { key, startX: e.clientX, startWidth: th.getBoundingClientRect().width }
    setDragging(key)
  }

  function moveDrag(e: PointerEvent<HTMLSpanElement>) {
    const d = drag.current
    if (!d) return
    const width = Math.max(MIN_WIDTH, d.startWidth + e.clientX - d.startX)
    setWidths((w) => ({ ...w, [d.key]: width }))
  }

  function endDrag() {
    if (!drag.current) return
    drag.current = null
    setDragging(null)
    saveWidths(name, widths)
  }

  return (
    <div className="grid-wrap" ref={wrapRef}>
      <table style={{ width: others + lastWidth }}>
        <colgroup>
          {columns.map((c) => (
            <col key={c.key} style={{ width: c.key === last ? lastWidth : widths[c.key] }} />
          ))}
        </colgroup>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" {...headProps?.(c)}>
                <div className="head">{renderHead(c)}</div>
                <span
                  className={'resizer' + (dragging === c.key ? ' active' : '')}
                  title="Drag to resize"
                  onPointerDown={(e) => startDrag(e, c.key)}
                  onPointerMove={moveDrag}
                  onPointerUp={endDrag}
                  onPointerCancel={endDrag}
                />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
