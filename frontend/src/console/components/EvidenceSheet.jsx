import { useEffect, useState } from 'react'
import Overlay from './Overlay'
import { fetchEvidence } from '../api'
import { count, signed } from './format'

/*
 * Where any number on screen explains itself.
 *
 * This exists because the shrunk point estimate is misleading in the one
 * direction that matters. A duo with a 61% raw win rate over 334 games
 * becomes +0.6 rating points, and without seeing the prior and the sample
 * size that reads as the model disagreeing with the data rather than the
 * model declining to over-read it.
 *
 * It is also what makes ADR-0007 structural rather than aspirational: a
 * figure resting on three games is required to say so at the moment someone
 * would otherwise trust it. The median duo in a patch window has five games.
 */

const KIND_LABEL = {
  hero: 'Hero rating',
  duo: 'Duo synergy',
  matchup: 'Cross-team matchup',
  ban: 'Ban value',
  composition: 'Lineup composition',
  cross: 'Lineup counter',
}

const KIND_BLURB = {
  hero: 'How often this hero’s side wins, shrunk toward even by the prior.',
  duo: 'How much these two over- or under-perform the sum of their individual ratings when drafted together.',
  matchup: 'How much the first hero over- or under-performs its rating when facing the second.',
  ban: 'How often the side that banned this hero goes on to win. It measures the ban, not the hero.',
  composition: 'How this lineup’s damage balance and mobility compare with an average one. Assessed only once a side holds all five picks.',
  cross: 'How the two lineups’ shapes stand against each other — which archetypes each side brings to answer the other. Assessed once both sides hold four picks.',
}

export default function EvidenceSheet({ reference, title, inline, onClose }) {
  const [state, setState] = useState({})
  // Composition is a property of a lineup, so the evidence endpoint - which
  // is addressed by hero name - has nothing to answer with. The term carries
  // its own breakdown instead, and there is nothing to fetch.
  const isInline = (reference?.kind === 'composition' || reference?.kind === 'cross')
    && Array.isArray(inline)

  // The payload records which reference it answered. Anything else is stale,
  // and recognising that is the same job as clearing state synchronously here
  // would have done - without a setState inside an effect.
  useEffect(() => {
    if (isInline) return undefined
    let live = true
    fetchEvidence(reference).then(({ data, error, missing }) => {
      if (live) setState({ for: reference, data, error, missing })
    })
    return () => { live = false }
  }, [reference, isInline])

  const answered = state.for === reference
  const { loading, data, error, missing } = isInline
    ? { loading: false, data: null, error: null, missing: false }
    : {
        loading: !answered,
        data: answered ? state.data : null,
        error: answered ? state.error : null,
        missing: answered ? state.missing : false,
      }

  return (
    <Overlay onClose={onClose} label={`Evidence for ${title}`}>
      <div className="sh-h">
        <div>
          <div className="t">{title}</div>
          <div className="s">
            {data ? KIND_LABEL[data.kind] ?? data.kind : 'Evidence'}
          </div>
        </div>
        {(data || isInline) && (
          <div className="v">
            <div className="n">
              {signed(isInline
                ? inline.reduce((sum, row) => sum + row.points, 0)
                : data.value)}
            </div>
            <div className="s">rating points</div>
          </div>
        )}
        <button type="button" className="x" onClick={onClose} aria-label="Close">✕</button>
      </div>

      {loading && <div className="empty">loading evidence…</div>}
      {error && <div className="err">Could not load evidence. {error}</div>}

      {!loading && missing && (
        <div className="empty">
          No evidence for this term.<br />
          These heroes have never appeared together in the corpus.
        </div>
      )}

      {isInline && (
        <CompositionBody rows={inline} kind={reference.kind} />
      )}
      {data && <Body data={data} />}
    </Overlay>
  )
}

function Body({ data }) {
  const { interval, observed, value, n, wins, raw_rate: rawRate, prior,
          shrinkage, effective_n: effectiveN, window, reliable } = data

  // The interval is on the observed rate, in the same units as the value, so
  // the reader can see the prior doing its work: a wide hatched band with the
  // point estimate pulled well inside it is the shrinkage, drawn.
  const bounds = interval ?? [-1, 1]
  const extent = Math.max(Math.abs(bounds[0]), Math.abs(bounds[1]), Math.abs(value), 1) * 1.15
  const toX = (v) => ((v + extent) / (2 * extent)) * 100

  return (
    <>
      {interval && (
        <div className="sh-ci">
          <div className="sh-lbl">95% interval on the observed rate</div>
          <div className="ci">
            <div className="rl" />
            <div className="zr" style={{ left: `${toX(0)}%` }} />
            <div
              className="bd"
              style={{ left: `${toX(bounds[0])}%`, right: `${100 - toX(bounds[1])}%` }}
            />
            <div className="pt" style={{ left: `${toX(value)}%` }} />
            <div className="sc">
              <span>{signed(-extent, 1)}</span>
              <span>0</span>
              <span>{signed(extent, 1)}</span>
            </div>
          </div>
        </div>
      )}

      <dl className="sh-b">
        <dt>What this is</dt>
        <dd>{KIND_BLURB[data.kind] ?? '—'}</dd>

        <dt>Evidence</dt>
        <dd>
          {n > 0
            ? <><b>{count(n)}</b> games, <b>{count(wins)}</b> wins — {(rawRate * 100).toFixed(1)}% raw</>
            : <>None. This combination has not occurred.</>}
        </dd>

        {n > 0 && (
          <>
            <dt>Observed</dt>
            <dd><b>{signed(observed)}</b> points from the data alone, before shrinkage</dd>

            <dt>Shrinkage</dt>
            <dd>
              {count(effectiveN)} effective games against a prior of <b>{count(prior)}</b>{' '}
              — pulled <b>{(shrinkage * 100).toFixed(0)}%</b> toward the expectation.
              {shrinkage > 0.9 && ' At this weight the figure is mostly prior, not evidence.'}
            </dd>
          </>
        )}

        {window && (
          <>
            <dt>Window</dt>
            <dd>
              {window.patch_from && window.patch_to
                ? <>patches <b>{window.patch_from}</b> → <b>{window.patch_to}</b>, </>
                : null}
              <b>{count(window.games)}</b> games, {window.date_from} → {window.date_to}
            </dd>
          </>
        )}
      </dl>

      {n > 0 && !reliable && (
        <p className="warn">
          <span className="mk">▲</span>
          <span>
            <b>Thin sample.</b> {count(n)} games is below the threshold at which this
            figure means anything on its own. Treat it as directional, not as a number.
          </span>
        </p>
      )}

      {data.kind === 'duo' && reliable && (
        <p className="warn">
          <span className="mk">▲</span>
          <span>
            <b>Well evidenced for a duo — and still small.</b> Duo terms across the
            whole model are worth a fraction of a win-probability point. Real signal,
            measured, but not what decides a draft.
          </span>
        </p>
      )}
    </>
  )
}


/*
 * The composition term, feature by feature.
 *
 * Shown against the average lineup rather than against zero, because the
 * weights are fitted on the difference between two sides and a raw feature
 * value carries a constant that means nothing on its own.
 *
 * Only rows that move the number are listed. `magic_spread` carries most of
 * it in every model fitted so far - damage-type balance is what the corpus
 * can actually see - and the archetype counts do close to nothing, which is
 * consistent with the archetype-pair prior having failed outright.
 */
function CompositionBody({ rows, kind = 'composition' }) {
  const material = rows.filter((row) => Math.abs(row.points) >= 0.05)
  const extent = Math.max(...rows.map((row) => Math.abs(row.points)), 1)

  return (
    <>
      <dl className="sh-b">
        <dt>What this is</dt>
        <dd>{KIND_BLURB[kind]}</dd>
      </dl>

      <div className="sh-b">
        {material.length === 0
          ? <div className="empty">This lineup sits at the average on every feature.</div>
          : material.map((row) => (
              <div key={row.feature} className="row">
                <span className="lab">{row.feature.replace(/_/g, ' ')}</span>
                <span className="num">
                  {row.baseline === undefined
                    ? row.value.toFixed(1)
                    : `${row.value.toFixed(2)} vs ${row.baseline.toFixed(2)}`}
                </span>
                <span className="gut">
                  <i
                    className="bar"
                    style={row.points >= 0
                      ? { left: '50%', width: `${(row.points / extent) * 48}%` }
                      : { left: `${50 - (-row.points / extent) * 48}%`,
                          width: `${(-row.points / extent) * 48}%` }}
                  />
                </span>
                <span className="num">{signed(row.points, 1)}</span>
              </div>
            ))}
      </div>

      <p className="warn">
        <span className="mk">▲</span>
        <span>
          <b>A lineup term, not a hero term.</b>{' '}
          {kind === 'cross'
            ? 'Worth about +0.0006 nats on rolling origin, and assessed only once both sides hold four picks — at three the measurement reverses.'
            : 'Worth about +0.001 nats on rolling origin and only assessed at five picks — below that the measurement does not hold up, so nothing is shown.'}
        </span>
      </p>
    </>
  )
}
