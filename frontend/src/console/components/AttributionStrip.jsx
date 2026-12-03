import { memo } from 'react'
import { signedPct } from './format'

const ORDER = ['hero', 'duo', 'matchup', 'ban', 'composition', 'cross', 'side']
const LABEL = {
  hero: 'Heroes', duo: 'Duos', matchup: 'Matchup', ban: 'Bans',
  // 'Comp' is each lineup against an average one; 'Counter' is the two
  // lineups against each other. Different questions, so different groups -
  // and 'Matchup' stays hero-versus-hero, which is a third thing again.
  composition: 'Comp', cross: 'Counter', side: 'Side',
}

// Composition is only assessed for a side holding all five picks, so its
// group is absent for most of a draft rather than zero. The button says which
// of the two it is, because a missing number and a measured zero mean
// opposite things.
const ABSENT = {
  composition: 'Not assessed until a side has five picks',
  cross: 'Not assessed until both sides have four picks',
}

/*
 * The five term groups, in win-probability points.
 *
 * Shown in probability rather than rating points on purpose. Rating space is
 * log-odds: a ban whose banning side wins 53% of the time earns +22 rating
 * points and sits beside a +36 hero term looking comparable, when it is worth
 * about 2.6 points of win probability. The interface shows the quantity a
 * person means when they ask how much something is worth.
 *
 * Each group is tappable and opens the evidence for its largest single term.
 */
function AttributionStrip({ groups, terms, onInspect }) {
  const ready = Boolean(groups)

  const largestIn = (kind) => {
    const within = (terms ?? []).filter((t) => t.kind === kind && t.ref)
    if (within.length === 0) return null
    return within.reduce((best, t) =>
      Math.abs(t.delta_wp) > Math.abs(best.delta_wp) ? t : best)
  }

  return (
    <div className="attr">
      {ORDER.map((kind) => {
        const group = groups?.[kind]
        const absent = !ready || (!group && ABSENT[kind])
        const value = group?.delta_wp ?? 0
        const negligible = Math.abs(value) < 0.001
        const top = ready ? largestIn(kind) : null
        return (
          <button
            key={kind}
            type="button"
            className="at"
            onClick={() => top && onInspect?.(top.ref, top.label, top.detail)}
            disabled={!top}
            title={
              !ready ? 'Loading evaluation'
                : absent || (top ? `Largest: ${top.label}` : 'No terms of this kind yet')
            }
          >
            <span className={`v ${negligible || absent ? 'zero' : ''}`}>
              {absent ? '—' : signedPct(value, 2)}
            </span>
            <span className="k">{LABEL[kind]}</span>
          </button>
        )
      })}
    </div>
  )
}

export default memo(AttributionStrip)
