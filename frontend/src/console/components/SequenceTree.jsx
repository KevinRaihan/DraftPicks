import HeroPortrait from './HeroPortrait'
import { pct } from './format'

/*
 * The next few actions, drawn as a tree.
 *
 * BPCoach's centrepiece, at fixed depth. It is a greedy beam - both sides
 * keep taking their own locally best move - not a solved line, and the header
 * says so. Depth is fixed so nothing has to expand: on a fixed-height shell,
 * growing a panel evicts another (ADR-0009).
 *
 * Only the first level branches. Below it each line follows its single best
 * continuation, which keeps three legible paths instead of twenty-seven
 * unreadable ones.
 *
 * Built from HTML rather than SVG. The previous version was an SVG scaled
 * with preserveAspectRatio="none", which stretches its own text - survivable
 * for a two-letter monogram and not for a hero's name. Naming the hero and
 * showing its portrait is what the panel is for, so the drawing gave way.
 * The portrait is fixed-width and the name truncates, so a narrow pane loses
 * the name and never the identity.
 */
export default function SequenceTree({ paths, loading, phase, onHero, selected }) {
  if (loading) return <div className="empty">searching…</div>
  if (!paths?.roots?.length) {
    // Three states look alike from here and must not read alike: the draft is
    // finished, the counts describe a position the sequence cannot reach, or
    // the search simply returned nothing.
    if (phase?.complete) return <div className="empty">Draft complete</div>
    if (phase?.error) {
      return (
        <div className="empty">
          Off sequence.<br />These pick and ban counts are not reachable.
        </div>
      )
    }
    return <div className="empty">No projection available</div>
  }

  const roots = paths.roots.slice(0, 3)

  return (
    <ul className="tree" aria-label="Projected draft sequence">
      {roots.map((root, rowIndex) => {
        const chain = chainOf(root)
        const best = rowIndex === 0
        const end = chain[chain.length - 1]
        return (
          <li key={root.hero} className={`tpath ${best ? 'on' : ''}`}>
            {chain.map((node, columnIndex) => (
              <TreeNode
                key={`${node.hero}-${columnIndex}`}
                node={node}
                first={columnIndex === 0}
                best={best}
                selected={selected === node.hero}
                onHero={onHero}
              />
            ))}
            <span className={`tsc ${best ? 'on' : ''}`}>
              {pct(end.win_probability)}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

function TreeNode({ node, first, best, selected, onHero }) {
  const banned = node.kind === 'ban'
  return (
    <>
      {!first && <span className="tlink" aria-hidden="true" />}
      <button
        type="button"
        className={`tnd ${node.team} ${node.kind ?? ''} ${selected ? 'sel' : ''}`}
        onClick={() => onHero?.(node.hero)}
        title={`${node.hero} — ${node.team} ${node.kind ?? ''}`.trim()}
      >
        {/* Only the leading line is saturated. Nine full-colour portraits
            would shout louder than the draft itself, and the design system
            spends colour on the heroes that matter (Design-System). */}
        <span className="tpt">
          <HeroPortrait hero={node.hero} active={best || selected} />
        </span>
        <span className="tnm">{node.hero}</span>
        {banned && <span className="tkd" aria-label="ban">✕</span>}
      </button>
    </>
  )
}

function chainOf(root) {
  const chain = [root]
  let node = root
  while (node.children?.length) {
    node = node.children[0]
    chain.push(node)
  }
  return chain
}
