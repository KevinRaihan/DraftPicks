/*
 * Number formatting.
 *
 * Centralised because the same figure must read identically everywhere: a
 * delta shown as "+2.4" in the suggestion list and "+2.40" in the evidence
 * sheet reads as two different numbers.
 */

export const pct = (value, digits = 1) =>
  value == null ? '—' : `${(value * 100).toFixed(digits)}`

export const signedPct = (value, digits = 2) => {
  if (value == null) return '—'
  const points = value * 100
  // An explicit sign on every delta, because positive and negative are never
  // distinguished by colour here.
  return `${points >= 0 ? '+' : '−'}${Math.abs(points).toFixed(digits)}`
}

export const signed = (value, digits = 2) => {
  if (value == null) return '—'
  return `${value >= 0 ? '+' : '−'}${Math.abs(value).toFixed(digits)}`
}

export const count = (value) =>
  value == null ? '—' : Math.round(value).toLocaleString('en-US')

/* Two-letter monogram standing in for a hero portrait. */
export const monogram = (name) => {
  if (!name) return '?'
  const words = name.replace(/[^A-Za-z .'-]/g, '').split(/[ .'-]+/).filter(Boolean)
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase()
  return name.slice(0, 2).toUpperCase()
}

export const roleLabel = (role) => {
  if (!role) return null
  return { gold_lane: 'gold', exp_lane: 'exp', mid_lane: 'mid', jungle: 'jungle', roam: 'roam' }[role] ?? role
}
