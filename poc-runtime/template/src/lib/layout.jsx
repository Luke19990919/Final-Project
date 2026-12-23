import React, { createContext, useContext } from 'react'

/** Layout archetype / navigation / component variants, chosen per idea in design_spec.layout (see poc-runtime/README.md「版面客製化」).
 *  Anything unknown falls back to today's look (catalog + top + default variants), so old specs are unchanged. */
export const ARCHETYPES = ['catalog', 'chat_first', 'dashboard', 'feed', 'wizard', 'map_list', 'calendar']
export const NAVS = ['top', 'bottom_tabs', 'sidebar', 'none']
export const VARIANTS = {
  card_grid: ['grid', 'list', 'compact', 'feed', 'map', 'calendar'],
  list: ['plain', 'timeline', 'compact', 'calendar', 'map'],
  hero: ['banner', 'split', 'minimal'],
  form: ['card', 'stepped'],
}
/** What each archetype implies when the spec names no variant for a component. */
const DEFAULTS = {
  chat_first: { hero: 'minimal' },
  dashboard: { card_grid: 'compact', list: 'compact', hero: 'minimal' },
  feed: { card_grid: 'feed', hero: 'minimal' },
  wizard: { form: 'stepped', hero: 'minimal' },
  map_list: { card_grid: 'map', list: 'map' },
  calendar: { list: 'calendar', card_grid: 'calendar' },
}
/** Page container width per archetype. */
export const FRAME = { catalog: 'max-w-5xl', chat_first: 'max-w-2xl', dashboard: 'max-w-6xl', feed: 'max-w-xl', wizard: 'max-w-xl', map_list: 'max-w-5xl', calendar: 'max-w-4xl' }

const Ctx = createContext({ archetype: 'catalog', nav: 'top', variants: {} })
export const useLayout = () => useContext(Ctx)

export function LayoutProvider({ layout, links = [], records = [], searchPage = '', children }) {
  const l = layout || {}
  const archetype = ARCHETYPES.includes(l.archetype) ? l.archetype : 'catalog'
  const nav = NAVS.includes(l.nav) ? l.nav : 'top'
  const variants = {}
  Object.entries(l.variants || {}).forEach(([t, v]) => { if ((VARIANTS[t] || []).includes(v)) variants[t] = v })
  return <Ctx.Provider value={{ archetype, nav, variants, links, records, searchPage }}>{children}</Ctx.Provider>
}

/** The variant to draw: the component's own `variant` > layout.variants[type] > the archetype's default > the plain look. */
export function useVariant(type, explicit) {
  const { archetype, variants } = useLayout()
  if (explicit && (VARIANTS[type] || []).includes(explicit)) return explicit
  return variants[type] || DEFAULTS[archetype]?.[type] || VARIANTS[type][0]
}

/** Wraps navbar + routes: with a sidebar the page content is pushed right of the fixed 14rem column (md and up). */
export function Shell({ children }) {
  const { nav, archetype } = useLayout()
  return <div className={nav === 'sidebar' ? 'md:pl-56' : ''} data-shell-nav={nav} data-shell-archetype={archetype}>{children}</div>
}
