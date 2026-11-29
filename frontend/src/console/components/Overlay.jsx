import { useEffect, useRef } from 'react'

/*
 * Modal container: focus trap, escape to dismiss, focus restored on close.
 *
 * Detail lives in overlays rather than inline expansion because the shell is
 * fixed height - growing a panel evicts something else. See ADR-0009.
 */
export default function Overlay({ onClose, label, children }) {
  const ref = useRef(null)
  const restoreTo = useRef(null)

  useEffect(() => {
    restoreTo.current = document.activeElement
    const node = ref.current
    const focusable = () =>
      node?.querySelectorAll(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
      ) ?? []

    focusable()[0]?.focus()

    const onKey = (event) => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        onClose()
        return
      }
      if (event.key !== 'Tab') return
      const items = Array.from(focusable())
      if (items.length === 0) return
      const first = items[0]
      const last = items[items.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      restoreTo.current?.focus?.()
    }
  }, [onClose])

  return (
    <div
      className="scrim"
      onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}
    >
      <div className="sheet" role="dialog" aria-modal="true" aria-label={label} ref={ref}>
        {children}
      </div>
    </div>
  )
}
