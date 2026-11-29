import { useCallback, useEffect, useMemo, useState } from 'react'
import './tokens.css'
import './console.css'
import {
  evaluateDraft, fetchChanges, fetchComposition, fetchMeta, fetchPaths,
  fetchSpec, fetchTempo, fetchTrend, suggestPicks,
} from './api'
import { useDraft } from './state/useDraft'
import TeamRail from './components/TeamRail'
import WinProbBar from './components/WinProbBar'
import AttributionStrip from './components/AttributionStrip'
import SuggestionList from './components/SuggestionList'
import EvidenceSheet from './components/EvidenceSheet'
import CompositionPanel from './components/CompositionPanel'
import SequenceTree from './components/SequenceTree'
import PathComparison from './components/PathComparison'
import MetaPanel from './components/MetaPanel'
import HeroContext from './components/HeroContext'
import { count } from './components/format'

/*
 * The draft console shell.
 *
 * Fixed height, three rows, never scrolls. Detail is an overlay; selection
 * repaints panels in place. See ADR-0009-Fixed-Shell-Overlay-Detail.
 */
export default function ConsoleApp({ roles = {} }) {
  const { state, pending, setPending, place, removeAt, reset } = useDraft()
  const [mode, setMode] = useState('exec')
  const [expanded, setExpanded] = useState(false)
  const [spec, setSpec] = useState(null)
  const [evaluation, setEvaluation] = useState(null)
  // The answer records which request it belongs to, so "still loading" is a
  // comparison rather than a flag someone has to remember to set and clear.
  // Setting a loading flag synchronously inside the effect is what this
  // replaces - see the effect below.
  const [answer, setAnswer] = useState({ for: null, rows: [], source: 'model', signals: null })
  // Which patch window the opening book is drawn from. Three patches is the
  // current meta, twenty is the season, and they disagree about most of the
  // list - so it is the owner's choice, not a constant.
  const [bookPatches, setBookPatches] = useState(3)
  const [error, setError] = useState(null)
  const [inspecting, setInspecting] = useState(null)
  const [focused, setFocused] = useState(null)      // hero shown in the context pane
  const [pathsState, setPathsState] = useState({ for: null, data: null })

  // One key identifies a request. Everything derived below asks "is what I am
  // holding the answer to the question currently on screen?", which is the
  // same question a loading flag answers, without the flag.
  const requestKey = useMemo(
    () => JSON.stringify([state, bookPatches]), [state, bookPatches],
  )
  const loading = answer.for !== requestKey
  const suggestions = answer.rows
  const suggestionSource = answer.source

  // The tree is only searched when expert mode is actually showing it, and
  // only when the draft is in a position the sequence can reach.
  const treeActive = mode === 'expert'
    && !evaluation?.phase?.error
    && !evaluation?.phase?.complete
  const paths = treeActive && pathsState.for === requestKey ? pathsState.data : null
  const pathsLoading = treeActive && pathsState.for !== requestKey
  const [composition, setComposition] = useState(null)
  const [meta, setMeta] = useState(null)
  const [trend, setTrend] = useState(null)
  const [changes, setChanges] = useState(null)
  const [tempo, setTempo] = useState(null)

  useEffect(() => {
    fetchSpec().then(({ data, error: cause }) => {
      if (cause) setError(cause)
      else setSpec(data)
    })
    // Window statistics describe the patch range, not the draft, so they are
    // fetched once rather than on every action.
    fetchMeta(8).then(({ data }) => setMeta(data))
    fetchChanges(8).then(({ data }) => setChanges(data))
    fetchTempo(8).then(({ data }) => setTempo(data))
  }, [])

  // Evaluation and suggestions are refetched together on every state change.
  // Superseded responses are discarded by generation rather than by comparing
  // payloads: a fast reply to an old draft must never overwrite a slow reply
  // to the current one.
  useEffect(() => {
    let live = true

    evaluateDraft(state).then(({ data, error: cause }) => {
      if (!live) return
      if (cause) {
        setError(cause)
        setAnswer({ for: requestKey, rows: [], source: 'model', signals: null })
        return
      }
      setError(null)
      setEvaluation(data)

      const phase = data.phase
      if (!phase?.team) {
        setAnswer({ for: requestKey, rows: [], source: 'model', signals: null })
        return
      }
      suggestPicks(state, phase.team, phase.kind, 200, bookPatches).then((result) => {
        if (!live) return
        setAnswer({
          for: requestKey,
          rows: result.data?.suggestions ?? [],
          source: result.data?.source ?? 'model',
          signals: result.data?.signals ?? null,
        })
      })
    })

    fetchComposition(state).then(({ data }) => { if (live) setComposition(data) })

    return () => { live = false }
  }, [state, bookPatches, requestKey])

  // The tree is only searched when expert mode is actually showing it.
  useEffect(() => {
    if (!treeActive) return undefined
    let live = true
    fetchPaths(state, 3, bookPatches).then(({ data }) => {
      if (!live) return
      setPathsState({ for: requestKey, data })
    })
    return () => { live = false }
  }, [state, bookPatches, requestKey, treeActive])

  // Sparklines only for what is on screen: the drafted heroes plus the most
  // present few, which is what MetaPanel renders.
  const trendKeys = useMemo(() => {
    if (!meta?.heroes?.length) return []
    const drafted = [...state.blue_picks, ...state.red_picks]
    const top = meta.heroes.slice(0, 7).map((h) => h.hero)
    return Array.from(new Set([...drafted, ...top])).slice(0, 12)
  }, [meta, state.blue_picks, state.red_picks])

  useEffect(() => {
    if (trendKeys.length === 0) return undefined
    let live = true
    fetchTrend(trendKeys, 8).then(({ data }) => { if (live) setTrend(data) })
    return () => { live = false }
  }, [trendKeys])

  const phase = evaluation?.phase
  const picksPerTeam = spec?.picks_per_team ?? 5
  const bansPerTeam = spec?.bans_per_team ?? 5

  const commit = useCallback((hero) => {
    if (!phase?.team || !phase?.kind) return
    place(phase.team, phase.kind, hero)
  }, [phase, place])

  // `inline` carries a term's own breakdown for kinds the evidence endpoint
  // cannot serve. Composition belongs to a lineup rather than to a hero, so
  // there is no name to look it up by; the term brings its own detail.
  const inspect = useCallback((reference, title, inline) => {
    if (reference) setInspecting({ reference, title, inline })
  }, [])

  const heroRef = useCallback((hero) => inspect({ kind: 'hero', a: hero }, hero), [inspect])

  // Tapping a hero anywhere in expert mode repaints the context pane in
  // place. It never opens anything, and never resizes a panel.
  const focus = useCallback((hero) => setFocused(hero), [])

  const windowLabel = useMemo(() => {
    const w = evaluation?.window
    if (!w) return null
    return `${count(w.games)} GAMES · ${w.patches} PATCHES`
  }, [evaluation])

  return (
    <div className="console">
      <div className={`shell ${mode} ${expanded ? 'expanded' : ''}`}>
        <header className="hdr">
          <div className="modes" role="group" aria-label="Visualization mode">
            <button type="button" aria-pressed={mode === 'exec'} onClick={() => setMode('exec')}>
              Exec
            </button>
            <button type="button" aria-pressed={mode === 'expert'} onClick={() => setMode('expert')}>
              Expert
            </button>
          </div>
          <div className="ctx">
            {phase?.phase && <span>PHASE <b>{phase.phase}</b></span>}
            {phase?.index != null && spec && (
              <span>ACTION <b>{Math.min(phase.index + 1, spec.total_actions)}/{spec.total_actions}</b></span>
            )}
            {windowLabel && <span>{windowLabel}</span>}
            {/*
              * Liquipedia's data is CC-BY-SA 3.0 and the licence requires
              * attribution wherever it is surfaced - which is everywhere in
              * this console, since every number on screen is derived from it.
              * It is an obligation, not a courtesy, so it lives in the shell
              * rather than behind a panel that can be closed.
              */}
            <a
              className="credit"
              href="https://liquipedia.net/mobilelegends/"
              target="_blank"
              rel="noreferrer license"
            >
              Data: Liquipedia CC-BY-SA 3.0
            </a>
            <button type="button" className="reset" onClick={reset}>Reset</button>
          </div>
        </header>

        {error && <div className="err">API unavailable — {error}</div>}

        <div className={`main ${mode}`}>
          <TeamRail
            team="blue"
            picks={state.blue_picks}
            bans={state.blue_bans}
            picksPerTeam={picksPerTeam}
            bansPerTeam={bansPerTeam}
            phase={phase}
            compact={mode === 'expert'}
            onRemove={removeAt}
            onHero={heroRef}
          />

          {mode === 'exec' ? (
            <div className="stage">
              <WinProbBar
                probability={evaluation?.win_probability}
                confidence={evaluation?.confidence}
              />
              <AttributionStrip
                groups={evaluation?.groups}
                terms={evaluation?.terms}
                onInspect={inspect}
              />
              <CompositionPanel
                groups={evaluation?.groups}
                terms={evaluation?.terms}
                composition={composition}
                loading={loading}
                picks={(state.blue_picks?.length ?? 0) + (state.red_picks?.length ?? 0)}
                onInspect={inspect}
              />
            </div>
          ) : (
            <ExpertPanels
              evaluation={evaluation}
              onInspect={inspect}
              paths={paths}
              pathsLoading={pathsLoading}
              meta={meta}
              trend={trend}
              changes={changes}
              tempo={tempo}
              focused={focused}
              onFocus={focus}
              drafted={[...state.blue_picks, ...state.red_picks]}
            />
          )}

          <TeamRail
            team="red"
            picks={state.red_picks}
            bans={state.red_bans}
            picksPerTeam={picksPerTeam}
            bansPerTeam={bansPerTeam}
            phase={phase}
            compact={mode === 'expert'}
            onRemove={removeAt}
            onHero={heroRef}
          />
        </div>

        <SuggestionList
          key={phase?.index ?? 'none'}
          suggestions={suggestions}
          signals={answer.signals}
          phase={phase}
          roles={roles}
          selected={pending}
          onSelect={setPending}
          onCommit={commit}
          onInspect={inspect}
          loading={loading}
          bookPatches={bookPatches}
          onBookPatches={setBookPatches}
          source={suggestionSource}
          expanded={expanded}
          onToggleExpand={() => setExpanded((v) => !v)}
        />
      </div>

      {inspecting && (
        <EvidenceSheet
          reference={inspecting.reference}
          title={inspecting.title}
          inline={inspecting.inline}
          onClose={() => setInspecting(null)}
        />
      )}
    </div>
  )
}

function ExpertPanels({
  evaluation, onInspect, paths, pathsLoading, meta, trend, changes, tempo,
  focused, onFocus, drafted,
}) {
  const terms = (evaluation?.terms ?? [])
    .filter((term) => term.ref)
    .sort((a, b) => Math.abs(b.delta_wp) - Math.abs(a.delta_wp))
    .slice(0, 10)

  return (
    <>
      <div className="quad">
        <div className="pane">
          <div className="pane-h">
            <span>Sequence</span><span className="ex">depth 3</span>
          </div>
          <div className="body">
            <SequenceTree
              paths={paths}
              loading={pathsLoading}
              phase={evaluation?.phase}
              onHero={onFocus}
              selected={focused}
            />
          </div>
        </div>
        <div className="pane">
          <div className="pane-h">
            <span>Paths</span><span className="ex">vs 50%</span>
          </div>
          <div className="body">
            <PathComparison
              paths={paths}
              loading={pathsLoading}
              phase={evaluation?.phase}
              onHero={onFocus}
              selected={focused}
            />
          </div>
        </div>
      </div>

      <div className="quad">
        <div className="pane">
          <div className="pane-h">
            <span>Attribution</span><span className="ex">win prob pts</span>
          </div>
          <div className="body wf">
            {terms.length === 0
              ? <div className="empty">No terms yet</div>
              : terms.map((term) => (
                  <Waterfall key={term.label} term={term} onInspect={onInspect} />
                ))}
          </div>
        </div>
        <div className="pane">
          <div className="pane-h">
            <span>{focused ? 'Hero' : 'Meta'}</span>
            <span className="ex">{focused ? focused : 'last 8 patches'}</span>
          </div>
          <div className="body">
            {focused ? (
              <HeroContext
                hero={focused}
                meta={meta}
                tempo={tempo}
                onInspect={onInspect}
                onClear={() => onFocus(null)}
              />
            ) : (
              <MetaPanel
                meta={meta}
                trend={trend}
                changes={changes}
                onHero={onFocus}
                drafted={drafted}
              />
            )}
          </div>
        </div>
      </div>
    </>
  )
}

function Waterfall({ term, onInspect }) {
  const points = term.delta_wp * 100
  const width = Math.min(48, Math.abs(points) * 8)
  const thin = (term.n ?? 0) < 30
  return (
    <button
      type="button"
      className="row"
      onClick={() => onInspect(term.ref, term.label, term.detail)}
    >
      <span className="lab">{term.label}</span>
      <span className="num">{points >= 0 ? '+' : '−'}{Math.abs(points).toFixed(2)}</span>
      <span className="gut">
        <i
          className={`bar ${thin ? 'thin' : ''}`}
          style={points >= 0
            ? { left: '50%', width: `${width}%` }
            : { left: `${50 - width}%`, width: `${width}%` }}
        />
      </span>
    </button>
  )
}
