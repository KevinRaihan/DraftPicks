/*
 * Render smoke test.
 *
 * `vite build` proves the module graph resolves; it does not prove a component
 * runs. This renders the console to a string with the API stubbed, which
 * catches undefined references and bad JSX before they reach a browser.
 */
import { renderToString } from 'react-dom/server'
import { createElement } from 'react'

const responses = {
  '/spec': {
    mode: 'tournament', label: 'Tournament', picks_per_team: 5, bans_per_team: 5,
    total_actions: 20,
    sequence: [{ index: 0, team: 'blue', kind: 'ban', phase: 'ban_1' }],
  },
  '/heroes': { heroes: [{ name: 'Zhuxin', role: 'mid_lane' }, { name: 'Marcel', role: null }], count: 2, with_role: 1 },
  '/draft/evaluate': {
    win_probability: 0.5492, rating: 41.1,
    groups: { hero: { points: 2.9, delta_wp: 0.0034 }, ban: { points: 32.8, delta_wp: 0.0392 } },
    terms: [{ kind: 'hero', team: 'blue', label: 'Zhuxin', points: 15.7, delta_wp: 0.019, n: 3693, ref: { kind: 'hero', a: 'Zhuxin' } }],
    confidence: { revealed: 0, half_width: 0.1 },
    window: { games: 29714, patches: 91, patch_from: '1.5.08', patch_to: '2.1.95a' },
    phase: { index: 0, team: 'blue', kind: 'ban', phase: 'ban_1', total: 20, complete: false },
  },
  '/draft/suggest': {
    suggestions: [{ hero: 'Zhuxin', after: 0.55, delta: 0.02, n: 3693, reliable: true },
                  { hero: 'Marcel', after: 0.54, delta: 0.01, n: 615, reliable: true }],
  },
  '/draft/step': {
    evaluation: {
      win_probability: 0.5492, rating: 41.1,
      groups: { hero: { points: 2.9, delta_wp: 0.0034 }, ban: { points: 32.8, delta_wp: 0.0392 } },
      terms: [{ kind: 'hero', team: 'blue', label: 'Zhuxin', points: 15.7, delta_wp: 0.019, n: 3693, ref: { kind: 'hero', a: 'Zhuxin' } }],
      confidence: { revealed: 0, half_width: 0.1 },
      window: { games: 29714, patches: 91, patch_from: '1.5.08', patch_to: '2.1.95a' },
      phase: { index: 0, team: 'blue', kind: 'ban', phase: 'ban_1', total: 20, complete: false },
    },
    suggestions: {
      source: 'book',
      suggestions: [{ hero: 'Zhuxin', after: 0.55, delta: 0.02, n: 3693, reliable: true },
                    { hero: 'Marcel', after: 0.54, delta: 0.01, n: 615, reliable: true }],
      signals: null,
    },
    composition: null,
  },
  '/draft/paths': {
    depth: 3, start_index: 0,
    roots: [{ hero: 'Hanabi', team: 'blue', kind: 'ban', win_probability: 0.61,
              children: [{ hero: 'Hylos', team: 'red', kind: 'ban', win_probability: 0.58, children: [] }] }],
    lines: [{ tag: 'A', final: 0.58,
              steps: [{ hero: 'Hanabi', team: 'blue', kind: 'ban', win_probability: 0.61 },
                      { hero: 'Hylos', team: 'red', kind: 'ban', win_probability: 0.58 }] }],
  },
  '/composition': {
    blue: { short: 0.562, long: 0.501, covered: 3, of: 3 },
    red: { short: 0.506, long: 0.562, covered: 3, of: 3 },
    short_max: 798, long_min: 1128, window_games: 3794,
  },
  '/meta': {
    patches: ['2.1.47', '2.1.95a'], games: 3794,
    heroes: [{ hero: 'Freya', presence: 0.886, pick_rate: 0.17, ban_rate: 0.71,
               picks: 655, games: 3794, win_rate: 0.53, win_low: 0.49,
               win_high: 0.57, bans: 2700, reliable: true }],
  },
  '/meta/trend': { patches: ['2.1.47', '2.1.95a'], series: { Freya: [0.9, 0.81] } },
  '/meta/changes': { changes: [{ hero: 'Freya', kind: 'buff', patch: '2.1.90', release: '2026-07-02' }] },
  '/meta/tempo': {
    heroes: [{ hero: 'Freya', short_rate: 0.704, short_n: 189, long_rate: 0.468,
               long_n: 158, scaling: -0.235, reliable: true }],
    games: 3794, short_max: 798, long_min: 1128,
  },
  '/vod/catalog': {
    available: true,
    matches: 12,
    teams: [{ team: 'Solar Wolves', games: 6, roster: [{ player: 'Zelmar', games: 6 }] }],
    players: [{ player: 'Zelmar', team: 'Solar Wolves', games: 6 }],
    message: null,
  },
}

globalThis.fetch = async (url) => {
  const path = String(url).replace(/^.*\/api\/v2/, '').split('?')[0]
  const body = responses[path]
  if (!body) return { ok: false, status: 404, text: async () => 'not found' }
  return { ok: true, status: 200, json: async () => body }
}

const { default: ConsoleApp } = await import('../src/console/ConsoleApp.jsx')
const { default: SuggestionList } = await import('../src/console/components/SuggestionList.jsx')
const { default: HeroPoolPanel } = await import('../src/console/components/HeroPoolPanel.jsx')
const html = renderToString(createElement(ConsoleApp, { roles: { Zhuxin: 'mid_lane' } }))
const poolPopulatedHtml = renderToString(createElement(HeroPoolPanel, {
  catalog: responses['/vod/catalog'],
  side: 'blue',
  selectedTeam: 'Solar Wolves',
  teamData: {
    available: true,
    has_data: true,
    team: 'Solar Wolves',
    sample_size: 6,
    players: [{ player: 'Zelmar', sample_size: 6, team_games: 6 }],
  },
  selectedPlayer: 'Zelmar',
  playerData: {
    available: true,
    has_data: true,
    player: 'Zelmar',
    team: 'Solar Wolves',
    sample_size: 6,
    wins: 4,
    win_games: 6,
    mvp_count: 2,
    mvp_games: 5,
    heroes: [
      {
        hero: 'Zhuxin',
        games: 4,
        wins: 3,
        win_games: 4,
        win_rate: 0.75,
        kills: 5.5,
        deaths: 1.5,
        assists: 7.0,
        kda_ratio: 8.33,
        kda_games: 4,
        avg_hero_damage: 64200,
        hero_damage_games: 3,
        avg_damage_taken: 31500,
        damage_taken_games: 3,
        mvp_count: 2,
        mvp_games: 3,
        top_final_items: [
          { name: 'Clock of Destiny', count: 3 },
          { name: 'Arcane Boots', count: 2 },
        ],
        items_games: 3,
        last_seen: '2025-10-12 18:00',
      },
      {
        hero: 'Marcel',
        games: 2,
        wins: 1,
        win_games: 2,
        win_rate: 0.5,
        kills: null,
        deaths: null,
        assists: null,
        kda_ratio: null,
        kda_games: 0,
        avg_hero_damage: null,
        hero_damage_games: 0,
        avg_damage_taken: null,
        damage_taken_games: 0,
        mvp_count: null,
        mvp_games: 0,
        top_final_items: [],
        items_games: 0,
        last_seen: null,
      },
    ],
  },
  loading: false,
  error: null,
  onSelectTeam: () => {},
  onSelectPlayer: () => {},
  onHero: () => {},
  onClose: () => {},
}))
const poolEmptyHtml = renderToString(createElement(HeroPoolPanel, {
  catalog: { available: true, matches: 12, teams: [], players: [], message: null },
  side: 'red',
  selectedTeam: '',
  teamData: null,
  selectedPlayer: 'GhostPlayer',
  playerData: {
    available: true,
    has_data: false,
    player: 'GhostPlayer',
    sample_size: 0,
    heroes: [],
    message: "No VOD games recorded for 'GhostPlayer'.",
  },
  loading: false,
  error: null,
  onSelectTeam: () => {},
  onSelectPlayer: () => {},
  onHero: () => {},
  onClose: () => {},
}))
const roleListHtml = renderToString(createElement(SuggestionList, {
  suggestions: [
    { hero: 'Angela', role: 'roam', role_pick_rate: 0.25, delta: 0.01, n: 100, reliable: true },
    { hero: 'Carmilla', role: 'roam', role_pick_rate: 0.10, delta: 0.05, n: 100, reliable: true },
  ],
  phase: { index: 19, team: 'blue', kind: 'pick', phase: 'pick_2' },
  roles: { Angela: 'roam', Carmilla: 'roam' },
  source: 'role',
  bookPatches: 3,
  onBookPatches: () => {},
  loading: false,
}))
const bookListHtml = renderToString(createElement(SuggestionList, {
  suggestions: [{ hero: 'Selena', book_rate: 0.4, pick_rate: 0.1, n: 100, reliable: true }],
  phase: { index: 0, team: 'blue', kind: 'ban', phase: 'ban_1' },
  roles: { Selena: 'jungle' },
  source: 'book',
  bookPatches: 3,
  onBookPatches: () => {},
  loading: false,
}))

const checks = [
  ['shell present', /class="shell\b/.test(html)],
  ['blue rail', html.includes('rail blue')],
  ['red rail', html.includes('rail red')],
  ['suggestion header', html.includes('Confirm') || html.includes('Select a hero')],
  ['composition panel', html.includes('Composition')],
  // A licence obligation, not a courtesy: Liquipedia's data is CC-BY-SA 3.0
  // and every number on screen derives from it. Asserted here so a layout
  // change cannot drop it silently.
  ['liquipedia attribution', html.includes('Liquipedia') && html.includes('CC-BY-SA')],
  ['pick sort toggle present', roleListHtml.includes('Picked ↓') && roleListHtml.includes('Δ wp')],
  ['window label outside ban_1', roleListHtml.includes('>window<') && bookListHtml.includes('>book<')],
  ['hero pools button in header', html.includes('Hero Pools') && html.includes('blue VOD team') && html.includes('red VOD team')],
  ['hero pool populated renders stats', poolPopulatedHtml.includes('Zelmar') && poolPopulatedHtml.includes('n=6 games') && poolPopulatedHtml.includes('Zhuxin') && poolPopulatedHtml.includes('8.33') && poolPopulatedHtml.includes('64,200') && poolPopulatedHtml.includes('31,500') && poolPopulatedHtml.includes('Clock of Destiny (3)') && poolPopulatedHtml.includes('2 MVP (n=5)')],
  ['hero pool empty state explicit', poolEmptyHtml.includes('No VOD games recorded') && poolEmptyHtml.includes('sample size: 0')],
  ['no raw undefined', !html.includes('undefined') && !roleListHtml.includes('undefined') && !poolPopulatedHtml.includes('undefined') && !poolEmptyHtml.includes('undefined')],
  ['no NaN', !html.includes('NaN') && !roleListHtml.includes('NaN') && !poolPopulatedHtml.includes('NaN') && !poolEmptyHtml.includes('NaN')],
]

let failed = 0
for (const [name, ok] of checks) {
  console.log(`${ok ? 'ok  ' : 'FAIL'}  ${name}`)
  if (!ok) failed += 1
}
console.log(`\nrendered ${html.length} bytes`)
process.exit(failed ? 1 : 0)
