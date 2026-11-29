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
export default function WinProbBar({ probability, confidence }) {
  if (probability == null) {
    return (
      <div className="wp">
        <div className="big">—</div>
        <div className="cap">Blue win probability</div>
      </div>
    )
  }

  const half = confidence?.half_width ?? 0.1
  const low = Math.max(0, probability - half)
  const high = Math.min(1, probability + half)
  const spread = high - low

  return (
    <div className="wp">
      <div className="big">
        {pct(probability)}<span className="pct">%</span>
      </div>
      <div className="cap">Blue win probability</div>
      <div className="track">
        <div className="rule" />
        <div className="cap-l" />
        <div className="cap-r" />
        <div
          className="band"
          style={{ left: `${low * 100}%`, right: `${(1 - high) * 100}%` }}
          title={`95% band ${pct(low)}–${pct(high)}%`}
        />
        <div className="mark" style={{ left: `${probability * 100}%` }} />
        <div className="ends">
          <span>BLUE</span>
          <span>
            {spread >= 0.18 ? 'wide — early draft' : `± ${pct(half, 1)} pts`}
          </span>
          <span>RED</span>
        </div>
      </div>
    </div>
  )
}
