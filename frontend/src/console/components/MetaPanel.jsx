import { pct } from './format'

/*
 * What the meta is doing, over the last few patches.
 *
 * The strongest and most reliable thing we can show. Presence is a count, so
 * it carries none of the outcome variance that makes win rates fragile, and
 * it moves violently - heroes swing sixty points of presence inside a year.
 * A model pooled over six years describes no patch that was ever played;
 * this panel is where that shows.
 */
export default function MetaPanel({ meta, trend, changes, loading, onHero, drafted }) {
  if (loading) return <div className="empty">loading meta…</div>
  if (!meta) {
    return (
      <div className="empty">
        Meta window unavailable.<br />
        The patch tables did not answer.
      </div>
    )
  }
  if (!meta.heroes?.length) {
    // A window that exists but holds nothing quotable is a different fact from
    // one that could not be built, and the games count is what tells them
    // apart for the reader.
    return (
      <div className="empty">
        No hero clears the reporting threshold in this window.<br />
        {meta.games != null
          ? `${meta.games.toLocaleString('en-US')} games across ${meta.patches?.length ?? 0} patches.`
          : 'The window carries no games.'}
      </div>
    )
  }

  // Heroes already in the draft first, then whatever is most present. The
  // panel should describe the game in front of you before the game at large.
  const inDraft = new Set(drafted ?? [])
  const rows = [...meta.heroes]
    .sort((a, b) => {
      const weight = (h) => (inDraft.has(h.hero) ? 1 : 0)
      return (weight(b) - weight(a)) || (b.presence - a.presence)
    })
    .slice(0, 7)

  const patches = trend?.patches ?? meta.patches ?? []
  const kinds = new Map()
  for (const change of changes?.changes ?? []) {
    if (!kinds.has(change.hero)) kinds.set(change.hero, change)
  }

  return (
    <div className="meta">
      {rows.map((hero) => {
        const series = trend?.series?.[hero.hero] ?? []
        const change = kinds.get(hero.hero)
        return (
          <button
            key={hero.hero}
            type="button"
            className={`mrow ${inDraft.has(hero.hero) ? 'in' : ''}`}
            onClick={() => onHero?.(hero.hero)}
          >
            <span className="nm">{hero.hero}</span>
            <span className="spark" aria-hidden="true">
              {series.length
                ? series.map((value, index) => (
                    <i
                      key={index}
                      className={index === series.length - 1 ? 'last' : ''}
                      style={{ height: value == null ? '1px' : `${Math.max(2, value * 100)}%` }}
                    />
                  ))
                : <i className="none" />}
            </span>
            <span className="pv">{pct(hero.presence, 0)}</span>
            <span className="tag">
              {change ? `${change.kind === 'buff' ? '↑' : change.kind === 'nerf' ? '↓' : '·'} ${change.patch}` : ''}
            </span>
          </button>
        )
      })}
      <div className="meta-foot">
        presence over {patches.length} patches
        {patches.length ? ` · ${patches[0]} → ${patches[patches.length - 1]}` : ''}
      </div>
    </div>
  )
}
