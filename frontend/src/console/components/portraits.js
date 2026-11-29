/*
 * Which heroes have a portrait on disk.
 *
 * Read from the same mapping the images were downloaded with, rather than
 * discovered by letting <img> fail: the dev server answers a missing file
 * with the SPA's index.html and a 200, so a failed load is indistinguishable
 * from a real error at the network layer. Asking first keeps the fallback a
 * decision instead of an accident, and costs one small fetch.
 */

let available = null
let inflight = null

export const safeName = (name) =>
  (name ?? '').toLowerCase().replace(/\s+/g, '_').replace(/'/g, '')
    .replace(/-/g, '_').replace(/\./g, '')

export function loadPortraitIndex() {
  if (available) return Promise.resolve(available)
  if (inflight) return inflight

  inflight = fetch('/heroes/hero_mapping.json')
    .then((response) => (response.ok ? response.json() : {}))
    .then((mapping) => {
      available = new Set(
        Object.values(mapping)
          .map((entry) => entry?.safe_name)
          .filter(Boolean),
      )
      return available
    })
    .catch(() => {
      // No mapping is a reason to show monograms, not to break the interface.
      available = new Set()
      return available
    })

  return inflight
}

export const hasPortrait = (hero) => {
  if (!available) return null   // not yet known
  return Boolean(hero) && available.has(safeName(hero))
}
