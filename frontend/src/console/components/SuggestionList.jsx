import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { count, pct, roleLabel, signedPct } from './format'
import HeroPortrait from './HeroPortrait'

/*
 * Ranked candidates. This is the hero picker.
 *
 * There is no browsable grid of 133 portraits: it cannot fit beside anything
 * else without the page scrolling, and the model already knows the order.
 * The list scrolls inside its own well, search reaches every hero, and
 * selection is a separate step from committing - a mis-tap under a draft
 * timer must not lock a pick.
 */
const BOOK_WINDOWS = [3, 8, 20]

export default function SuggestionList({
  suggestions, phase, roles, selected, onSelect, onCommit, onInspect, loading,
  source = 'model', bookPatches = 3, onBookPatches,
}) {
  const [query, setQuery] = useState('')
  const [pickSort, setPickSort] = useState('picked')
  // Roving tabindex: one row is in the tab order and the arrow keys move
  // between them. Sixty candidates must not be sixty tab stops, and the
  // games count could not be reached at all while the row was a <button>
  // with a click handler on a <span> inside it.
  const [active, setActive] = useState(0)
  const wellRef = useRef(null)
  const rowRefs = useRef([])

  // No effect resets query or active on a phase change: the parent keys this
  // component on phase.index, so React discards the state and remounts. That
  // is what keys are for, and it removes a synchronous setState in an effect.

  const grouped = source === 'role'

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = needle
      ? suggestions.filter((row) => row.hero.toLowerCase().includes(needle))
      : suggestions
    if (!grouped || pickSort !== 'delta') return filtered
    const roleOrder = new Map()
    for (const row of filtered) {
      const key = row.role ?? ''
      if (!roleOrder.has(key)) roleOrder.set(key, roleOrder.size)
    }
    return [...filtered].sort((a, b) => (
      roleOrder.get(a.role ?? '') - roleOrder.get(b.role ?? '')
      || (b.delta ?? -Infinity) - (a.delta ?? -Infinity)
    ))
  }, [suggestions, query, grouped, pickSort])

  useEffect(() => { if (wellRef.current) wellRef.current.scrollTop = 0 }, [query])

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

  // On an empty draft every candidate moves the number by less than a
  // hundredth of a point, so the column reads +0.00 all the way down and looks
  // broken. It is not - the model genuinely cannot separate first picks, and
  // saying so is better than adding decimal places to noise.
  const flat = suggestions.length > 1
    && Math.max(...suggestions.map((row) => Math.abs(row.delta ?? 0))) < 0.005

  // The opening book ranks on how often professionals ban a hero before the
  // first pick. That is an observed rate, not a model output, and it replaces
  // the Δ wp column rather than sitting beside it - the model cannot order
  // these bans at all, so showing its number here would invite a comparison
  // that means nothing.
  const book = source === 'book'
  // The second ban phase ranks by what the ban takes away from the opponent -
  // presence in the current patch among heroes they could still field. Also
  // an observed rate, also not the model, and on a different axis from the
  // book: the book is "dangerous this patch", this is "dangerous given the
  // board". See pipeline/rating/threat.py.
  const threat = source === 'threat'
  const observed = book || threat || grouped

  return (
    <div className={`sug ${acting ?? ''}`}>
      <div className="sug-h">
        <span className={`ph ${acting ?? ''}`}>
          {acting ? <>{acting} <span className="who">·</span> {kind}</> : 'Draft complete'}
        </span>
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
          placeholder={`type to filter ${suggestions.length} heroes`}
          aria-label="Filter heroes"
        />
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
                className={`sort-h ${pickSort === 'picked' ? 'on' : ''}`}
                aria-pressed={pickSort === 'picked'}
                onClick={() => { setPickSort('picked'); setActive(0) }}
              >
                {`Picked${pickSort === 'picked' ? ' ↓' : ''}`}
              </button>
            ) : (book ? 'Banned' : threat ? 'Presence' : 'Δ wp')}
          </span>
          <span role="columnheader" className="af">
            {grouped ? (
              <button
                type="button"
                className={`sort-h ${pickSort === 'delta' ? 'on' : ''}`}
                aria-pressed={pickSort === 'delta'}
                onClick={() => { setPickSort('delta'); setActive(0) }}
              >
                {`Δ wp${pickSort === 'delta' ? ' ↓' : ''}`}
              </button>
            ) : (book ? 'Picked' : threat ? 'Win' : 'After')}
          </span>
          <span role="columnheader" className="nn">Games</span>
        </div>

        {loading && <div className="empty">calculating…</div>}

        {!loading && book && (
          <p className="sug-note">
            Opening book — ranked by how often professionals ban these heroes
            before the first pick, over the last {bookPatches} patches. Not a
            model output: the rating term for bans adds the same amount to
            every candidate and cannot order them.
          </p>
        )}

        {!loading && grouped && (
          <p className="sug-note">
            Grouped by the roles still to fill,{' '}
            {pickSort === 'delta'
              ? 'sorted inside each group by the model’s Δ wp for the current board. Click Picked to return to patch pick rates.'
              : `ranked inside each group by how often professionals pick that hero in that role over the last ${bookPatches} patches. Click Δ wp to sort by the model’s board view.`}
          </p>
        )}

        {!loading && threat && (
          <p className="sug-note">
            Denial bans — ranked by what the ban takes away from the opponent:
            presence over the last {bookPatches} patches, among heroes their
            lineup could still give a role to. A win rate shown dim is below
            the sample size at which it means anything on its own.
          </p>
        )}

        {!loading && !observed && flat && (
          <p className="sug-note">
            Every candidate is within 0.5 of a win-probability point here. The
            model cannot separate these picks, and the order below is not
            meaningful — it is ranked, but on differences too small to trust.
          </p>
        )}

        {!loading && rows.length === 0 && (
          <div className="empty">
            {query ? `No hero matches “${query}”` : 'No candidates available'}
          </div>
        )}

        {!loading && rows.map((row, index) => {
          const role = roleLabel(roles?.[row.hero])
          const opensGroup = grouped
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
              <span role="gridcell" className="nm">{row.hero}</span>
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
