import { memo } from 'react'
import { pct, signedPct } from './format'

/*
 * Blue and red compared on the properties a draft actually determines.
 *
 * Modelled on the composition bars broadcasts show, and deliberately shorter
 * than them. Their graphic carries damage potential, survivability,
 * controllability and push ability on a clean 0-10 scale, available the
 * instant a draft ends. Nothing in a public feed carries the damage, deaths,
 * crowd control or objective data those would need, which means they are a
 * vendor's lookup table rather than a measurement. We do not have it and do
 * not invent it - see ADR-0007.
 *
 * What is measured here: hero strength and counters come from the model;
 * early and late game come from win rate conditioned on game duration, which
 * 99.5% of games record.
 */
function CompositionPanel({
  groups, composition, onInspect, terms, loading, picks,
}) {
  const heroPoints = groups?.hero?.delta_wp ?? null
  const counterPoints = groups?.matchup?.delta_wp ?? null
  const blue = composition?.blue
  const red = composition?.red

  // Three distinct states, because "nothing drafted yet", "still waiting on the
  // server" and "the server has nothing to say" are different facts and a
  // single grey line for all three tells the reader none of them.
  //
  // The heading is rendered in every case. It is this panel's only label -
  // nothing outside supplies one - so an early return took the word
  // "Composition" off the screen along with the bars.
  const unavailable = loading
    ? 'measuring composition…'
    : !picks
      ? 'Nothing drafted yet. Composition compares two lineups; there are none.'
      : (heroPoints == null && counterPoints == null && !blue && !red)
        ? 'No composition for this draft. The model answered, but carried no lineup figures.'
        : null

  const minutes = (seconds) => (seconds == null ? '—' : `${(seconds / 60).toFixed(0)}m`)

  const largest = (kind) => {
    const within = (terms ?? []).filter((t) => t.kind === kind && t.ref)
    if (!within.length) return null
    return within.reduce((a, b) => (Math.abs(b.delta_wp) > Math.abs(a.delta_wp) ? b : a))
  }

  return (
    <div className={`comp ${unavailable ? 'idle' : ''}`}>
      <div
        className="comp-h"
        title="Damage, survivability, control and push require per-game telemetry public feeds do not carry and are omitted."
      >
        <span>Composition</span>
        <span className="src">
          {unavailable
            ? (!picks ? 'awaits first pick' : unavailable)
            : composition?.window_games
              ? `${composition.window_games.toLocaleString('en-US')} games`
              : 'model'}
        </span>
      </div>

      {!unavailable && (
      <div className="comp-rows">
      <Diverging
        label="Hero rating"
        unit="win prob pts"
        blue={heroPoints}
        red={heroPoints == null ? null : -heroPoints}
        format={(v) => signedPct(v, 2)}
        scale={0.06}
        onInspect={() => {
          const top = largest('hero')
          if (top) onInspect?.(top.ref, top.label)
        }}
      />

      <Diverging
        label="Counter index"
        unit="win prob pts"
        blue={counterPoints}
        red={counterPoints == null ? null : -counterPoints}
        format={(v) => signedPct(v, 2)}
        scale={0.03}
        onInspect={() => {
          const top = largest('matchup')
          if (top) onInspect?.(top.ref, top.label)
        }}
      />

      <Diverging
        label={`Early game · under ${minutes(composition?.short_max)}`}
        unit="win rate"
        blue={blue?.short}
        red={red?.short}
        format={(v) => `${pct(v)}`}
        scale={0.12}
        note={coverage(blue, red)}
      />

      <Diverging
        label={`Late game · over ${minutes(composition?.long_min)}`}
        unit="win rate"
        blue={blue?.long}
        red={red?.long}
        format={(v) => `${pct(v)}`}
        scale={0.12}
        note={coverage(blue, red)}
      />
      </div>
      )}
    </div>
  )
}

function coverage(blue, red) {
  if (!blue || !red) return null
  if (blue.covered === blue.of && red.covered === red.of) return null
  // A lineup averaged from two heroes must not read like one averaged from five.
  return `${blue.covered}/${blue.of} · ${red.covered}/${red.of} heroes have enough games`
}

/*
 * One row: blue value on the left, red on the right, a shared centre line.
 * The two halves are the only place colour appears, and it is filled - the
 * bar states which side the advantage belongs to.
 */
function Diverging({ label, unit, blue, red, format, scale = 1, note, onInspect }) {
  const missing = blue == null || red == null
  const spread = missing ? 0 : Math.max(-1, Math.min(1, ((blue - red) / 2) / scale))
  const half = Math.abs(spread) * 50

  return (
    <div className="cmp-row">
      <div className="cmp-lab">
        <span>{label}</span>
        <span className="u">{note ?? unit}</span>
      </div>
      <div className="cmp-body">
        <button
          type="button"
          className="cmp-v blue"
          onClick={onInspect}
          disabled={!onInspect}
        >
          {missing ? '—' : format(blue)}
        </button>
        <span className="cmp-bar">
          <i className="axis" />
          {!missing && spread > 0 && (
            <i className="fill blue" style={{ right: '50%', width: `${half}%` }} />
          )}
          {!missing && spread < 0 && (
            <i className="fill red" style={{ left: '50%', width: `${half}%` }} />
          )}
        </span>
        <button
          type="button"
          className="cmp-v red"
          onClick={onInspect}
          disabled={!onInspect}
        >
          {missing ? '—' : format(red)}
        </button>
      </div>
    </div>
  )
}

export default memo(CompositionPanel)
