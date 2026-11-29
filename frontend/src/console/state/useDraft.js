import { useCallback, useMemo, useState } from 'react'

/*
 * Draft state and the turn order that follows from it.
 *
 * The sequence is never tracked as a separate cursor. It is derived from the
 * counts by the server, which owns shared/draft_spec.json - v1.x kept a
 * client-side index alongside the lists and they drifted, which is how the
 * backend came to search for the wrong team's move.
 */

const EMPTY = { blue_picks: [], red_picks: [], blue_bans: [], red_bans: [] }

const slotKey = (team, kind) => `${team}_${kind}s`

export function useDraft() {
  const [state, setState] = useState(EMPTY)
  const [pending, setPending] = useState(null)

  const place = useCallback((team, kind, hero) => {
    setState((current) => {
      const key = slotKey(team, kind)
      if (Object.values(current).some((list) => list.includes(hero))) return current
      return { ...current, [key]: [...current[key], hero] }
    })
    setPending(null)
  }, [])

  const undo = useCallback((team, kind) => {
    setState((current) => {
      const key = slotKey(team, kind)
      if (current[key].length === 0) return current
      return { ...current, [key]: current[key].slice(0, -1) }
    })
    setPending(null)
  }, [])

  const removeAt = useCallback((team, kind, index) => {
    setState((current) => {
      const key = slotKey(team, kind)
      return { ...current, [key]: current[key].filter((_, i) => i !== index) }
    })
    setPending(null)
  }, [])

  const reset = useCallback(() => {
    setState(EMPTY)
    setPending(null)
  }, [])

  const taken = useMemo(
    () => new Set([...state.blue_picks, ...state.red_picks,
                   ...state.blue_bans, ...state.red_bans]),
    [state],
  )

  return { state, taken, pending, setPending, place, undo, removeAt, reset }
}

export { EMPTY }
