import { memo, useEffect, useState } from 'react'
import { monogram } from './format'
import { hasPortrait, loadPortraitIndex, safeName } from './portraits'

/*
 * A hero's portrait, falling back to a monogram.
 *
 * Portraits are the only saturated colour on screen, which is the whole
 * reason the rest of the interface is monochrome - the eye should go to the
 * heroes. Inactive ones desaturate so the active one carries without adding
 * a single new hue (Design-System).
 *
 * All 133 heroes have a portrait as of 2026-09-02. The monogram fallback is
 * kept for the next hero the corpus learns about before an image is fetched,
 * and it is a monogram rather than a generic silhouette because a placeholder
 * that looks like a portrait is a placeholder you stop noticing.
 * backend/scripts/check_hero_images.py is what notices.
 */
function HeroPortrait({ hero, active = true, className = '' }) {
  const [failed, setFailed] = useState(false)
  const [ready, setReady] = useState(hasPortrait(hero) !== null)

  useEffect(() => {
    if (ready) return undefined
    let live = true
    loadPortraitIndex().then(() => { if (live) setReady(true) })
    return () => { live = false }
  }, [ready])

  if (!hero) return <span className={`portrait empty ${className}`} />

  // Until the index is known, show the monogram rather than firing a request
  // that may 200 with the SPA shell.
  const known = ready ? hasPortrait(hero) : false
  if (failed || !known) {
    return (
      <span className={`portrait mono ${active ? '' : 'dim'} ${className}`}>
        {monogram(hero)}
      </span>
    )
  }

  const slug = safeName(hero)
  return (
    <span className={`portrait ${active ? '' : 'dim'} ${className}`}>
      <picture>
        <source srcSet={`/heroes/thumb/${slug}.jpg`} type="image/jpeg" />
        <img
          src={`/heroes/head/${slug}.png`}
          alt=""
          width="64"
          height="64"
          loading="lazy"
          decoding="async"
          draggable="false"
          onError={() => setFailed(true)}
        />
      </picture>
    </span>
  )
}

export default memo(HeroPortrait)
