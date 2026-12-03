import { memo } from 'react'
import { pct } from './format'

/*
 * Blue win probability, with a band that widens early in the draft.
 *
 * The band is not decoration. At pick one the model genuinely does not know,
 * and a bare percentage would claim precision the evaluation does not support
 * - the whole model beats a coin flip by about 0.006 nats. See
 * docs/04-ml/Patch-Aware-Weighting.md.
 *
 * Blue and red appear only as end-caps labelling the ends of the track. The
 * track itself is never filled or gradiented.
 */
function WinProbBar({ probability, confidence }) {
  const ready = probability != null
  const half = confidence?.half_width ?? 0.1
  const prob = ready ? probability : 0.5
  const low = Math.max(0, prob - half)
  const high = Math.min(1, prob + half)
  const spread = high - low

  return (
    <div className="wp">
      <div className="big">
        {ready ? <>{pct(prob)}<span className="pct">%</span></> : '—'}
      </div>
      <div className="cap">Blue win probability</div>
      <div className="track">
        <div className="rule" />
        <div className="cap-l" />
        <div className="cap-r" />
        {ready && (
          <>
            <div
              className="band"
              style={{ left: `${low * 100}%`, right: `${(1 - high) * 100}%` }}
              title={`95% band ${pct(low)}–${pct(high)}%`}
            />
            <div className="mark" style={{ left: `${prob * 100}%` }} />
          </>
        )}
        <div className="ends">
          <span>BLUE</span>
          <span>
            {!ready ? 'loading…' : spread >= 0.18 ? 'wide — early draft' : `± ${pct(half, 1)} pts`}
          </span>
          <span>RED</span>
        </div>
      </div>
    </div>
  )
}

export default memo(WinProbBar)
