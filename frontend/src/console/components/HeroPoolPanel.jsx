import { useState } from 'react'
import HeroPortrait from './HeroPortrait'
import Overlay from './Overlay'

/*
 * Player hero-pool panel backed by DraftVision's standalone vod.db (T-0159).
 *
 * Works in both Exec and Expert modes via the fixed-shell overlay (ADR-0009).
 * Every missing or unrecorded case renders an explicit empty state rather than
 * guessing or showing zeroes (ADR-0007).
 */
export default function HeroPoolPanel({
  catalog,
  side,
  selectedTeam,
  teamData,
  selectedPlayer,
  playerData,
  loading,
  error,
  onSelectTeam,
  onSelectPlayer,
  onHero,
  onClose,
}) {
  const [draftInput, setDraftInput] = useState(selectedPlayer ?? '')

  const teams = catalog?.teams ?? []
  const players = catalog?.players ?? []
  const roster = teamData?.players ?? []

  const submitSearch = (event) => {
    event.preventDefault()
    const trimmed = draftInput.trim()
    if (trimmed) onSelectPlayer(trimmed)
  }

  const pickPlayer = (name) => {
    setDraftInput(name)
    onSelectPlayer(name)
  }

  return (
    <Overlay onClose={onClose} label="Player VOD Hero Pools">
      <div className="pool-sheet">
        <div className="pool-head">
          <div>
            <div className="pool-title">
              Player Hero Pools
              {side && <span className={`pool-side ${side}`}>{side.toUpperCase()}</span>}
            </div>
            <div className="pool-sub">
              {catalog?.available
                ? `${catalog.matches} VOD matches · ${players.length} players`
                : catalog?.message ?? 'No VOD data loaded.'}
            </div>
          </div>
          <button type="button" className="pool-close" onClick={onClose}>Close</button>
        </div>

        <div className="pool-controls">
          <label className="pool-field">
            <span>Team</span>
            <select
              aria-label="Select VOD team"
              value={selectedTeam ?? ''}
              onChange={(e) => onSelectTeam(side ?? 'blue', e.target.value)}
            >
              <option value="">All / none</option>
              {teams.map((t) => (
                <option key={t.team} value={t.team}>
                  {t.team} (n={t.games})
                </option>
              ))}
            </select>
          </label>

          <form className="pool-search" onSubmit={submitSearch}>
            <label className="pool-field">
              <span>Player IGN</span>
              <input
                type="text"
                aria-label="Lookup player IGN"
                placeholder="Type player IGN…"
                value={draftInput}
                onChange={(e) => setDraftInput(e.target.value)}
                list="vod-player-list"
              />
            </label>
            <datalist id="vod-player-list">
              {players.map((p) => (
                <option key={p.player} value={p.player}>
                  {p.team ? `${p.team} · n=${p.games}` : `n=${p.games}`}
                </option>
              ))}
            </datalist>
            <button type="submit" className="pool-go">Look up</button>
          </form>
        </div>

        {selectedTeam && (
          <div className="pool-roster">
            <div className="pool-sec-h">
              <span>{selectedTeam} roster</span>
              {teamData?.has_data && <span className="ex">n={teamData.sample_size} matches</span>}
            </div>
            {roster.length > 0 ? (
              <div className="pool-chips">
                {roster.map((p) => (
                  <button
                    key={p.player}
                    type="button"
                    className={`pool-chip ${selectedPlayer?.toLowerCase() === p.player.toLowerCase() ? 'on' : ''}`}
                    onClick={() => pickPlayer(p.player)}
                  >
                    <span>{p.player}</span>
                    <span className="n">n={p.team_games ?? p.sample_size}</span>
                  </button>
                ))}
              </div>
            ) : (
              !loading && (
                <div className="pool-empty">
                  {teamData?.message ?? `No VOD roster recorded for '${selectedTeam}'.`}
                </div>
              )
            )}
          </div>
        )}

        <div className="pool-body">
          {error && <div className="pool-empty">Failed to load VOD hero pool — {error}</div>}
          {loading && <div className="pool-empty">Loading VOD hero pool…</div>}

          {!loading && !error && !selectedPlayer && !selectedTeam && (
            <div className="pool-empty">
              {catalog?.available && players.length > 0
                ? 'Pick a team on either rail or enter a player IGN to inspect their VOD hero pool.'
                : catalog?.message ?? 'No VOD data available.'}
            </div>
          )}

          {!loading && !error && selectedPlayer && playerData && !playerData.has_data && (
            <div className="pool-empty">
              {playerData.message ?? `No VOD games recorded for '${selectedPlayer}'.`}
              {' '}(sample size: 0)
            </div>
          )}

          {!loading && !error && playerData?.has_data && (
            <>
              <div className="pool-summary">
                <b>{playerData.player}</b>
                {playerData.team && <span className="tag">{playerData.team}</span>}
                <span className="n">{`n=${playerData.sample_size} games`}</span>
                {playerData.win_games > 0 ? (
                  <span className="n">
                    {`${playerData.wins}W–${playerData.win_games - playerData.wins}L (${Math.round((playerData.wins / playerData.win_games) * 100)}%)`}
                  </span>
                ) : (
                  <span className="n">win/loss unrecorded</span>
                )}
                {playerData.mvp_games > 0 && playerData.mvp_count != null && (
                  <span className="n">{`${playerData.mvp_count} MVP (n=${playerData.mvp_games})`}</span>
                )}
              </div>

              <div className="pool-table-wrap">
                <table className="pool-table">
                  <thead>
                    <tr>
                      <th>Hero</th>
                      <th className="num">Games (n)</th>
                      <th className="num">Wins</th>
                      <th className="num">K / D / A</th>
                      <th className="num">KDA</th>
                      <th className="num">Avg Dmg</th>
                      <th className="num">Avg Taken</th>
                      <th className="num">MVP</th>
                      <th>Top Final Items</th>
                      <th className="num">Last seen</th>
                    </tr>
                  </thead>
                  <tbody>
                    {playerData.heroes.map((row) => (
                      <tr key={row.hero}>
                        <td>
                          <button
                            type="button"
                            className="pool-hero-btn"
                            onClick={() => onHero?.(row.hero)}
                          >
                            <span className="pool-tile"><HeroPortrait hero={row.hero} /></span>
                            <span>{row.hero}</span>
                          </button>
                        </td>
                        <td className="num">{row.games}</td>
                        <td className="num">
                          {row.win_games > 0
                            ? `${row.wins}/${row.win_games} (${Math.round(row.win_rate * 100)}%)`
                            : '—'}
                        </td>
                        <td className="num">
                          {row.kda_games > 0 ? (
                            <>
                              {`${row.kills.toFixed(1)} / ${row.deaths.toFixed(1)} / ${row.assists.toFixed(1)}`}
                              {' '}
                              <span className="pool-n">{`(n=${row.kda_games})`}</span>
                            </>
                          ) : '—'}
                        </td>
                        <td className="num">
                          {row.kda_ratio != null ? row.kda_ratio.toFixed(2) : '—'}
                        </td>
                        <td className="num">
                          {row.hero_damage_games > 0 && row.avg_hero_damage != null ? (
                            <>
                              {row.avg_hero_damage.toLocaleString('en-US')}
                              {' '}
                              <span className="pool-n">{`(n=${row.hero_damage_games})`}</span>
                            </>
                          ) : '—'}
                        </td>
                        <td className="num">
                          {row.damage_taken_games > 0 && row.avg_damage_taken != null ? (
                            <>
                              {row.avg_damage_taken.toLocaleString('en-US')}
                              {' '}
                              <span className="pool-n">{`(n=${row.damage_taken_games})`}</span>
                            </>
                          ) : '—'}
                        </td>
                        <td className="num">
                          {row.mvp_games > 0 && row.mvp_count != null ? (
                            <>
                              {row.mvp_count}
                              {' '}
                              <span className="pool-n">{`(n=${row.mvp_games})`}</span>
                            </>
                          ) : '—'}
                        </td>
                        <td className="pool-items-cell">
                          {row.top_final_items?.length > 0 ? (
                            <>
                              {row.top_final_items.map((it) => `${it.name} (${it.count})`).join(', ')}
                              {' '}
                              <span className="pool-n">{`(n=${row.items_games})`}</span>
                            </>
                          ) : '—'}
                        </td>
                        <td className="num">
                          {row.last_seen ? row.last_seen.slice(0, 10) : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </div>
    </Overlay>
  )
}
