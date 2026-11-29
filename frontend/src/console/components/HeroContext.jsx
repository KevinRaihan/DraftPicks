import { useEffect, useState } from 'react'
import { fetchEvidence } from '../api'
import { count, pct, signed } from './format'
import HeroPortrait from './HeroPortrait'

/*
 * One hero, in place. The panel that repaints on selection.
 *
 * This is the "details on demand" half of BPCoach's rule, done without
 * anything expanding: the box is a fixed size and always full. When no hero
 * is selected it hands the space back to the meta panel rather than sitting
 * empty.
 */
export default function HeroContext({ hero, meta, tempo, onInspect, onClear }) {
  const [rating, setRating] = useState(null)
  // Only the payload fetched for the hero currently shown counts; anything
  // else is a reply to a hero the reader has already moved on from.
  const shown = rating?.hero === hero ? rating.data : null

  // The payload carries the hero it is for, so a stale one is recognised
  // rather than cleared. Clearing it synchronously here would be a setState
  // inside an effect, and the mismatch check does the same job.
  useEffect(() => {
    if (!hero) return undefined
    let live = true
    fetchEvidence({ kind: 'hero', a: hero }).then(({ data }) => {
      if (live) setRating({ hero, data })
    })
    return () => { live = false }
  }, [hero])

  const row = meta?.heroes?.find((h) => h.hero === hero)
  const pace = tempo?.heroes?.find((h) => h.hero === hero)

  return (
    <div className="hero-ctx">
      <div className="hc-top">
        <HeroPortrait hero={hero} className="hc-face" />
        <div>
          <div className="hc-name">{hero}</div>
          <div className="hc-sub">
            {row ? `${count(row.picks)} picks · ${count(row.bans)} bans in window` : 'not in this window'}
          </div>
        </div>
        <button type="button" className="hc-back" onClick={onClear}>← meta</button>
      </div>

      {row ? (
        <>
          <Metric label="presence" value={row.presence} />
          <Metric label="pick" value={row.pick_rate} />
          <Metric label="ban" value={row.ban_rate} />
          <Metric
            label="win"
            value={row.win_rate}
            n={row.picks}
            thin={!row.reliable}
            interval={row.win_rate != null ? [row.win_low, row.win_high] : null}
          />
        </>
      ) : (
        <div className="empty">
          {/* This panel only sees the meta window, so it cannot tell "never
              played" from "not played lately" and must not claim either. */}
          {meta
            ? <>{hero} has no games in the current window.<br />
                Earlier games may exist outside it.</>
            : 'Meta window unavailable.'}
        </div>
      )}

      {pace?.reliable && (
        <div className="hc-div">
          <div className="hc-lbl">by game length</div>
          <Metric label="early" value={pace.short_rate} n={pace.short_n} />
          <Metric label="late" value={pace.long_rate} n={pace.long_n} />
          <div className="hc-scale">
            scales {pace.scaling >= 0 ? 'up' : 'down'} {signed(pace.scaling * 100, 1)} pts
          </div>
        </div>
      )}

      {shown && (
        <button
          type="button"
          className="hc-rating"
          onClick={() => onInspect?.({ kind: 'hero', a: hero }, hero)}
        >
          <span>model rating</span>
          <b>{signed(shown.value)}</b>
          <span className="n">{count(shown.n)} games</span>
        </button>
      )}
    </div>
  )
}

function Metric({ label, value, thin, interval }) {
  return (
    <div className="metric">
      <span className="k">{label}</span>
      <span className="t">
        <i
          className={`f ${thin ? 'thin' : ''}`}
          style={{ width: `${Math.max(1, (value ?? 0) * 100)}%` }}
        />
        {interval && interval[0] != null && (
          <i
            className="ci"
            style={{
              left: `${interval[0] * 100}%`,
              width: `${Math.max(1, (interval[1] - interval[0]) * 100)}%`,
            }}
          />
        )}
      </span>
      <span className="n">{value == null ? '—' : pct(value, 1)}</span>
    </div>
  )
}
