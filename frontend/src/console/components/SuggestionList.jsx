import { Fragment, memo, useEffect, useMemo, useRef, useState } from 'react'
import { count, pct, roleLabel, signedPct } from './format'
import HeroPortrait from './HeroPortrait'

const BOOK_WINDOWS = [3, 8, 20]
const ROLE_FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'exp_lane', label: 'Exp' },
  { key: 'jungle', label: 'Jungle' },
  { key: 'mid_lane', label: 'Mid' },
  { key: 'gold_lane', label: 'Gold' },
  { key: 'roam', label: 'Roam' },
]

function SuggestionList({
  suggestions, phase, roles, selected, onSelect, onCommit, onInspect, loading,
  source = 'model', bookPatches = 3, onBookPatches, signals = null,
  expanded = false, onToggleExpand,
}) {
  const [query, setQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState('all')
  const [sortBy, setSortBy] = useState('primary')
  const [active, setActive] = useState(0)
  const wellRef = useRef(null)
  const rowRefs = useRef([])

  const grouped = source === 'role'
  const book = source === 'book'
  const threat = source === 'threat'
  const observed = book || threat || grouped

  const availableRoles = useMemo(() => {
    const present = new Set()
    for (const row of suggestions) {
      if (row.role) present.add(row.role)
      const primary = roles?.[row.hero]
      if (primary) present.add(primary)
    }
    return present
  }, [suggestions, roles])

  const effectiveRole = roleFilter !== 'all' && availableRoles.has(roleFilter)
    ? roleFilter
    : 'all'

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = suggestions.filter((row) => {
      if (needle && !row.hero.toLowerCase().includes(needle)) return false
      if (effectiveRole === 'all') return true
      if (grouped) return row.role === effectiveRole
      return (row.role ?? roles?.[row.hero]) === effectiveRole
    })

    if (sortBy === 'primary') return filtered

    if (grouped) {
      const roleOrder = new Map()
      for (const row of filtered) {
        const key = row.role ?? ''
        if (!roleOrder.has(key)) roleOrder.set(key, roleOrder.size)
      }
      const cmp = sortBy === 'delta'
        ? (a, b) => (b.delta ?? -Infinity) - (a.delta ?? -Infinity)
        : (a, b) => (b.n ?? 0) - (a.n ?? 0)
      return [...filtered].sort((a, b) => (
        (effectiveRole === 'all' ? roleOrder.get(a.role ?? '') - roleOrder.get(b.role ?? '') : 0)
        || cmp(a, b)
      ))
    }

    if (book && sortBy === 'secondary') {
      return [...filtered].sort((a, b) => (b.pick_rate ?? -1) - (a.pick_rate ?? -1))
    }
    if (threat && sortBy === 'secondary') {
      return [...filtered].sort((a, b) => (b.window_win_rate ?? -1) - (a.window_win_rate ?? -1))
    }
    if (sortBy === 'games') {
      return [...filtered].sort((a, b) => (b.n ?? 0) - (a.n ?? 0))
    }
    return filtered
  }, [suggestions, query, effectiveRole, grouped, book, threat, sortBy, roles])

  useEffect(() => {
    if (wellRef.current) wellRef.current.scrollTop = 0
  }, [query, effectiveRole, sortBy])

  const acting = phase?.team
  const kind = phase?.kind

  const move = (event) => {
    const last = rows.length - 1
    if (last < 0) return
    const to = {
      ArrowDown: Math.min(active + 1, last),
      ArrowUp: Math.max(active - 1, 0),
      Home: 0,
      End: last,
    }[event.key]
    if (to === undefined) return
    event.preventDefault()
    setActive(to)
    rowRefs.current[to]?.focus()
  }

  const maxN = useMemo(
    () => Math.max(1, ...suggestions.map((row) => row.n ?? 0)),
    [suggestions],
  )

  const sortOptions = grouped
    ? [
        { key: 'primary', label: 'Picked' },
        { key: 'delta', label: 'Δ wp' },
        { key: 'games', label: 'Games' },
      ]
    : book
      ? [
          { key: 'primary', label: 'Banned' },
          { key: 'secondary', label: 'Picked' },
        ]
      : threat
        ? [
            { key: 'primary', label: 'Presence' },
            { key: 'secondary', label: 'Win' },
          ]
        : [
            { key: 'primary', label: 'Δ wp' },
            { key: 'games', label: 'Games' },
          ]

  const showGroupHeaders = grouped && effectiveRole === 'all' && !query.trim()

  return (
    <div className={`sug ${acting ?? ''}`}>
      <div className="sug-h">
        <span className={`ph ${acting ?? ''}`}>
          {acting ? <>{acting} <span className="who">·</span> {kind}</> : 'Draft complete'}
        </span>

        <div className="role-pills" role="group" aria-label="Filter by role">
          {ROLE_FILTERS.map((rf) => {
            const disabled = rf.key !== 'all' && !availableRoles.has(rf.key)
            const activePill = effectiveRole === rf.key
            return (
              <button
                key={rf.key}
                type="button"
                className={`rpill ${activePill ? 'on' : ''}`}
                aria-pressed={activePill}
                disabled={disabled}
                onClick={() => { setRoleFilter(rf.key); setActive(0) }}
              >
                {rf.label}
              </button>
            )
          })}
        </div>

        <div className="sort-pills" role="group" aria-label="Sort candidates">
          {sortOptions.map((opt) => {
            const on = sortBy === opt.key
            return (
              <button
                key={opt.key}
                type="button"
                className={`spill ${on ? 'on' : ''}`}
                aria-pressed={on}
                onClick={() => { setSortBy(opt.key); setActive(0) }}
              >
                {on ? `${opt.label} ↓` : opt.label}
              </button>
            )
          })}
        </div>

        {observed && onBookPatches && (
          <label className="bookw">
            <span>{book ? 'book' : 'window'}</span>
            <select
              value={bookPatches}
              onChange={(event) => onBookPatches(Number(event.target.value))}
              aria-label={book ? 'Patch window for the opening book' : 'Patch window for meta rates'}
            >
              {BOOK_WINDOWS.map((n) => (
                <option key={n} value={n}>last {n}</option>
              ))}
            </select>
          </label>
        )}

        <input
          value={query}
          onChange={(event) => { setQuery(event.target.value); setActive(0) }}
          placeholder={`filter ${rows.length} heroes`}
          aria-label="Filter heroes"
        />

        {onToggleExpand && (
          <button
            type="button"
            className="expand-btn"
            aria-pressed={expanded}
            onClick={onToggleExpand}
            title={expanded ? 'Restore balanced view' : 'Expand hero table'}
          >
            {expanded ? 'Compact' : 'Expand'}
          </button>
        )}

        <button
          type="button"
          className="commit"
          disabled={!selected}
          onClick={() => selected && onCommit(selected)}
        >
          {selected ? `Confirm ${selected}` : 'Select a hero'}
        </button>
      </div>

      <div
        className="sug-b"
        ref={wellRef}
        role="grid"
        aria-label={`Candidate ${kind ?? 'hero'}s`}
        aria-rowcount={rows.length + 1}
        onKeyDown={move}
      >
        <div className="srow head" role="row">
          <span role="columnheader" /><span role="columnheader" />
          <span role="columnheader">Hero</span>
          <span role="columnheader">Role</span>
          <span role="columnheader">Evidence</span>
          <span role="columnheader" className="dl">
            {grouped ? (
              <button
                type="button"
                className={`sort-h ${sortBy === 'primary' ? 'on' : ''}`}
                aria-pressed={sortBy === 'primary'}
                onClick={() => { setSortBy('primary'); setActive(0) }}
              >
                {`Picked${sortBy === 'primary' ? ' ↓' : ''}`}
              </button>
            ) : (book ? 'Banned' : threat ? 'Presence' : 'Δ wp')}
          </span>
          <span role="columnheader" className="af">
            {grouped ? (
              <button
                type="button"
                className={`sort-h ${sortBy === 'delta' ? 'on' : ''}`}
                aria-pressed={sortBy === 'delta'}
                onClick={() => { setSortBy('delta'); setActive(0) }}
              >
                {`Δ wp${sortBy === 'delta' ? ' ↓' : ''}`}
              </button>
            ) : (book ? 'Picked' : threat ? 'Win' : 'After')}
          </span>
          <span role="columnheader" className="nn">Games</span>
        </div>

        {loading && <div className="empty">calculating…</div>}

        {!loading && book && signals?.opponent_threats?.length > 0 && (
          <div className="sug-signals" role="region" aria-label="Signaled opponent picks">
            <span className="sig-lab">Signaled by opponent bans</span>
            <div className="sig-chips">
              {signals.opponent_threats.map((sig) => (
                <button
                  key={sig.hero}
                  type="button"
                  className={`sig-chip ${selected === sig.hero ? 'sel' : ''}`}
                  onClick={() => onSelect(sig.hero)}
                  onDoubleClick={() => onCommit(sig.hero)}
                  title={`${sig.signaled_by} ban -> ${sig.hero} picked ${pct(sig.rate)} vs ${pct(sig.baseline)} baseline (${sig.count}/${sig.ban_games} games)`}
                >
                  <span className="sig-h">{sig.hero}</span>
                  <span className="sig-m">{sig.lift.toFixed(2)}× via {sig.signaled_by}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {!loading && rows.length === 0 && (
          <div className="empty">
            {query ? `No hero matches “${query}”` : 'No candidates available'}
          </div>
        )}

        {!loading && rows.map((row, index) => {
          const role = roleLabel(row.role ?? roles?.[row.hero])
          const opensGroup = showGroupHeaders
            && row.role
            && (index === 0 || rows[index - 1].role !== row.role)
          const isSelected = selected === row.hero
          return (
            <Fragment key={row.hero}>
              {opensGroup && (
                <div className="srowg" role="row">
                  <span role="gridcell">{roleLabel(row.role) ?? row.role}</span>
                </div>
              )}
              <div
                role="row"
                aria-selected={isSelected}
                tabIndex={index === active ? 0 : -1}
                ref={(node) => { rowRefs.current[index] = node }}
                className={`srow ${isSelected ? 'sel' : ''}`}
                onFocus={() => setActive(index)}
                onClick={() => onSelect(row.hero)}
                onDoubleClick={() => onCommit(row.hero)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    onSelect(row.hero)
                  }
                }}
              >
                <span role="gridcell" className="rk">{query ? '·' : index + 1}</span>
                <span role="gridcell" className="tl">
                  <HeroPortrait hero={row.hero} active={isSelected} />
                </span>
                <span role="gridcell" className="nm">
                  {row.hero}
                  {book && row.telegraph && (
                    <span
                      className="tell-tag"
                      title={`Banning ${row.hero} historically signals ${row.telegraph.hero} (${pct(row.telegraph.rate)} vs ${pct(row.telegraph.baseline)}, n=${row.telegraph.count}/${row.telegraph.ban_games})`}
                    >
                      → {row.telegraph.hero} {row.telegraph.lift.toFixed(2)}×
                    </span>
                  )}
                </span>
                <span role="gridcell" className={`ro ${role ? '' : 'none'}`}>
                  {role ?? 'no role data'}
                </span>
                <span role="gridcell" className="ebar">
                  <i
                    className={row.reliable ? '' : 'thin'}
                    style={{ width: `${Math.max(2, ((row.n ?? 0) / maxN) * 100)}%` }}
                  />
                </span>
                <span role="gridcell" className="dl">
                  {book ? pct(row.book_rate)
                    : threat ? pct(row.presence ?? null)
                      : grouped ? pct(row.role_pick_rate ?? null)
                        : signedPct(row.delta)}
                </span>
                <span role="gridcell" className={`af ${threat && !row.window_reliable ? 'thin' : ''}`}>
                  {book ? pct(row.pick_rate ?? null)
                    : threat ? pct(row.window_win_rate ?? null)
                      : grouped ? signedPct(row.delta)
                        : pct(row.after)}
                </span>
                <span role="gridcell" className="nn">
                  <button
                    type="button"
                    className="nnb"
                    onClick={(event) => {
                      event.stopPropagation()
                      onInspect?.({ kind: 'hero', a: row.hero }, row.hero)
                    }}
                    aria-label={`Evidence for ${row.hero}, ${count(row.n)} games`}
                  >
                    {count(row.n)}
                  </button>
                </span>
              </div>
            </Fragment>
          )
        })}
      </div>
    </div>
  )
}

export default memo(SuggestionList)
