/*
 * Client for the v2 console API.
 *
 * Every call returns { data, error } rather than throwing. A panel that
 * cannot load its data must render an empty state, not a blank space or a
 * plausible-looking zero - see ADR-0007-No-Fabricated-Data.
 */

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'
const V2 = `${BASE}/api/v2`

async function request(path, options) {
  try {
    const response = await fetch(`${V2}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    })
    if (!response.ok) {
      // 404 on an evidence lookup is a real answer - the term does not exist -
      // so it is returned as a null payload rather than an error string.
      if (response.status === 404) return { data: null, error: null, missing: true }
      const detail = await response.text()
      return { data: null, error: `${response.status}: ${detail.slice(0, 200)}` }
    }
    return { data: await response.json(), error: null }
  } catch (cause) {
    if (cause?.name === 'AbortError') return { data: null, error: null, aborted: true }
    return { data: null, error: cause.message ?? 'Network error' }
  }
}

const post = (path, body, options) =>
  request(path, { method: 'POST', body: JSON.stringify(body), ...options })

export const evaluateDraft = (state) => post('/draft/evaluate', state)

export const suggestPicks = (state, team, kind, limit = 60, bookPatches = 3) =>
  post('/draft/suggest', { ...state, team, kind, limit, book_patches: bookPatches })

export const stepDraft = (
  state,
  bookPatches = 3,
  { limit = 200, compositionPatches = 8, signal } = {},
) =>
  post(
    '/draft/step',
    { ...state, limit, book_patches: bookPatches, composition_patches: compositionPatches },
    { signal },
  )

export const fetchEvidence = (ref) => post('/evidence', ref)

export const fetchSpec = () => request('/spec')

export const fetchMeta = (patches = 8) => request(`/meta?patches=${patches}`)

export const fetchTrend = (heroes, patches = 8, { signal } = {}) =>
  request(`/meta/trend?heroes=${encodeURIComponent(heroes.join(','))}&patches=${patches}`, { signal })

export const fetchChanges = (patches = 8) => request(`/meta/changes?patches=${patches}`)

export const fetchHeroes = () => request('/heroes')

export const fetchPaths = (state, depth = 3, bookPatches = 3, { signal } = {}) =>
  post(`/draft/paths?depth=${depth}&book_patches=${bookPatches}`, state, { signal })

export const fetchComposition = (state, patches = 8) =>
  post(`/composition?patches=${patches}`, state)

export const fetchTempo = (patches = 8) => request(`/meta/tempo?patches=${patches}`)

export const fetchBook = (patches = 3) => request(`/book?patches=${patches}`)

export const fetchVodCatalog = (minTeamGames = 1) =>
  request(`/vod/catalog?min_team_games=${minTeamGames}`)

export const fetchPlayerHeroPool = (player, { signal } = {}) =>
  request(`/vod/players/${encodeURIComponent(player)}/hero-pool`, { signal })

export const fetchTeamHeroPools = (team, { signal } = {}) =>
  request(`/vod/teams/${encodeURIComponent(team)}/hero-pools`, { signal })
