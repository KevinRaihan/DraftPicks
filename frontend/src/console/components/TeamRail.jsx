import { memo } from 'react'
import HeroPortrait from './HeroPortrait'

/*
 * One team's picks and bans.
 *
 * The team colour is a filled block carrying the label - BLUE 3/5 - not an
 * edge accent. A hairline of colour is decoration; a block that states who it
 * belongs to is the identifier doing a job. The same block marks the acting
 * side in the suggestion header, so "whose turn" is one shape everywhere.
 */
function TeamRail({
  team, picks, bans, picksPerTeam, bansPerTeam, phase, compact, onRemove, onHero,
  selectedTeam, vodTeams = [], onPickTeam, onOpenPool,
}) {
  const isTurn = (kind) => phase?.team === team && phase?.kind === kind

  const pickSlots = Array.from({ length: picksPerTeam }, (_, i) => picks[i] ?? null)
  const banSlots = Array.from({ length: bansPerTeam }, (_, i) => bans[i] ?? null)
  const nextPick = picks.length
  const nextBan = bans.length

  return (
    <div className={`rail ${team}`}>
      <div className="rail-lab">
        <span>{compact ? (team === 'blue' ? 'B' : 'R') : team.toUpperCase()}</span>
        <span>{picks.length}/{picksPerTeam}</span>
      </div>

      {onPickTeam && (
        <div className="rail-vod">
          <select
            className="rail-team-sel"
            aria-label={`${team} VOD team`}
            value={selectedTeam ?? ''}
            onChange={(e) => onPickTeam(team, e.target.value)}
          >
            <option value="">{compact ? 'Team…' : 'Pick team…'}</option>
            {vodTeams.map((t) => (
              <option key={t.team} value={t.team}>
                {t.team} ({t.games})
              </option>
            ))}
          </select>
          {selectedTeam && onOpenPool && (
            <button
              type="button"
              className="rail-pool-btn"
              onClick={() => onOpenPool(team, selectedTeam)}
              title={`Show ${selectedTeam} VOD hero pools`}
            >
              {compact ? 'VOD' : 'Pools'}
            </button>
          )}
        </div>
      )}

      {pickSlots.map((hero, index) => (
        <button
          key={`p${index}`}
          type="button"
          className={[
            'slot',
            hero ? 'filled' : 'empty',
            hero ? 'active' : '',
            !hero && isTurn('pick') && index === nextPick ? 'turn' : '',
          ].join(' ')}
          onClick={() => (hero ? onHero?.(hero) : null)}
          onDoubleClick={() => (hero ? onRemove?.(team, 'pick', index) : null)}
          aria-label={hero ? `${team} pick ${index + 1}: ${hero}` : `${team} pick ${index + 1} empty`}
        >
          <span className="tile">
            {hero ? <HeroPortrait hero={hero} /> : index + 1}
          </span>
          {!compact && <span className="nm">{hero ?? '—'}</span>}
        </button>
      ))}

      <div className="bans">
        {banSlots.map((hero, index) => (
          <button
            key={`b${index}`}
            type="button"
            className={[
              'ban',
              hero ? 'filled' : '',
              !hero && isTurn('ban') && index === nextBan ? 'turn' : '',
            ].join(' ')}
            onClick={() => (hero ? onHero?.(hero) : null)}
            onDoubleClick={() => (hero ? onRemove?.(team, 'ban', index) : null)}
            title={hero ? `${team} ban: ${hero}` : `${team} ban ${index + 1}`}
            aria-label={hero ? `${team} ban ${index + 1}: ${hero}` : `${team} ban ${index + 1} empty`}
          >
            {hero ? <HeroPortrait hero={hero} active={false} /> : index + 1}
          </button>
        ))}
      </div>
    </div>
  )
}

export default memo(TeamRail)
