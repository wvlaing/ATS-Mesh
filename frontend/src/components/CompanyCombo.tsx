import { useEffect, useId, useMemo, useRef, useState } from 'react'

type Props = {
  value: string
  onChange: (value: string) => void
  names: string[] // every company, whether or not it has filters yet
  onPick: () => void // a name was chosen from the list
}

/** "Applies to" box: type to narrow the list, or click one. */
export function CompanyCombo({ value, onChange, names, onPick }: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(-1) // highlighted suggestion, for the arrow keys
  const listRef = useRef<HTMLUListElement>(null)
  const listId = useId()

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    const starts = names.filter((n) => n.toLowerCase().startsWith(q))
    const inside = names.filter((n) => !n.toLowerCase().startsWith(q) && n.toLowerCase().includes(q))
    return [...starts, ...inside]
  }, [names, query])
  const shown = open && matches.length > 0

  useEffect(() => {
    listRef.current?.children[active]?.scrollIntoView({ block: 'nearest' })
  }, [active])

  function show(q: string) {
    setQuery(q)
    setActive(-1)
    setOpen(true)
  }

  function pick(name: string) {
    onChange(name)
    setOpen(false)
    onPick()
  }

  function move(step: 1 | -1) {
    const n = matches.length
    setActive((a) => (a < 0 ? (step === 1 ? 0 : n - 1) : (a + step + n) % n))
  }

  return (
    <div className="combo">
      <label>
        Applies to
        <input
          name="applies_to"
          placeholder="All Companies, or a company"
          role="combobox"
          aria-controls={listId}
          aria-expanded={shown}
          autoComplete="off"
          required
          value={value}
          onFocus={(e) => {
            e.currentTarget.select() // typing replaces the old name
            show('')
          }}
          onChange={(e) => {
            onChange(e.target.value)
            show(e.target.value)
          }}
          onBlur={() => setOpen(false)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault()
              if (shown) move(e.key === 'ArrowDown' ? 1 : -1)
              else show(value)
            } else if (e.key === 'Enter' && shown && active >= 0) {
              e.preventDefault() // pick the highlighted name, don't submit yet
              pick(matches[active])
            } else if (e.key === 'Escape' && shown) {
              e.stopPropagation() // close the list only, not the whole add bar
              setOpen(false)
            }
          }}
        />
      </label>
      <ul id={listId} ref={listRef} className="company-list" role="listbox" hidden={!shown}>
        {matches.map((name, i) => (
          <li
            key={name}
            role="option"
            aria-selected={i === active}
            className={i === active ? 'on' : undefined}
            onMouseDown={(e) => {
              e.preventDefault() // keep focus in the box
              pick(name)
            }}
          >
            {name}
          </li>
        ))}
      </ul>
    </div>
  )
}
