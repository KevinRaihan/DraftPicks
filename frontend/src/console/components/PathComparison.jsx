import { pct } from './format'

/*
 * Where each projected line ends up, against even.
 *
 * Bars are marked by position and label rather than hue: a line below 50%
 * sits left of the axis and prints its own number. Red and blue stay reserved
 * for team identity.
 */
export default function PathComparison({ paths, loading, phase, onHero, selected }) {
  if (loading) return <div className="empty">searching…</div>
  const lines = paths?.lines ?? []
  if (!lines.length) {
    if (phase?.complete) return <div className="empty">Draft complete</div>
    if (phase?.error) return <div className="empty">Off sequence</div>
    return <div className="empty">No lines to compare</div>
  }

  const labelled = lines.slice(0, 4).map((line, index) => ({
    ...line,
    tag: String.fromCharCode(65 + index),
    opener: line.steps[0],
  }))

  return (
    <div className="paths">
      {labelled.map((line) => {
        const offset = line.final - 0.5
        const width = Math.min(48, Math.abs(offset) * 320)
        return (
          <button
            key={line.tag}
            type="button"
            className={`prow ${selected === line.opener.hero ? 'sel' : ''}`}
            onClick={() => onHero?.(line.opener.hero)}
          >
            <span className="tag">{line.tag}</span>
            <span className="who">
              {line.steps.map((s) => s.hero).join(' → ')}
            </span>
            <span className="num">{pct(line.final)}</span>
            <span className="gut">
              <i className="axis" />
              <i
                className="bar"
                style={offset >= 0
                  ? { left: '50%', width: `${width}%` }
                  : { left: `${50 - width}%`, width: `${width}%` }}
              />
            </span>
          </button>
        )
      })}
      <div className="paths-foot">greedy beam · both sides take their best move</div>
    </div>
  )
}
