/** Our own tooltip for buttons and links, instead of the slow browser one. Icon buttons use their accessible name. */
export function initTooltip() {
  const tip = document.createElement('div')
  if (!('popover' in tip)) return // Old browsers keep the native title.
  tip.className = 'app-tooltip'; tip.popover = 'manual'; tip.setAttribute('aria-hidden', 'true')
  document.body.append(tip)
  let target: HTMLElement | null = null, timer = 0

  const hide = () => { clearTimeout(timer); target = null; if (tip.matches(':popover-open')) tip.hidePopover() }
  function show(element: HTMLElement, delay: number) {
    if (element === target) return
    hide()
    const shown = element.innerText.trim()
    if (element.title) { element.dataset.tip = element.title; element.removeAttribute('title') }
    const text = element.dataset.tip ?? (shown ? '' : element.ariaLabel ?? '')
    if (!text || shown.includes(text)) return
    target = element
    timer = window.setTimeout(() => {
      if (!element.isConnected) return hide()
      tip.textContent = text; tip.showPopover()
      const box = element.getBoundingClientRect(), { offsetWidth: width, offsetHeight: height } = tip
      const below = box.bottom + 6 + height <= innerHeight
      tip.style.left = `${Math.max(8, Math.min(innerWidth - width - 8, box.left + (box.width - width) / 2))}px`
      tip.style.top = `${below ? box.bottom + 6 : box.top - height - 6}px`
    }, delay)
  }
  const find = (event: Event) => event.target instanceof Element ? event.target.closest<HTMLElement>('button,a') : null
  document.addEventListener('pointerover', event => {
    if (event.pointerType !== 'mouse') return
    const element = find(event)
    if (element) show(element, 250); else hide()
  })
  document.addEventListener('focusin', event => { const element = find(event); if (element?.matches(':focus-visible')) show(element, 0) })
  for (const name of ['focusout', 'pointerdown', 'keydown', 'scroll', 'hashchange']) addEventListener(name, hide, true)
  document.documentElement.addEventListener('pointerleave', hide)
}
