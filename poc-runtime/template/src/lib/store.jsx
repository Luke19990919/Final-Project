import React, { createContext, useContext, useState, useCallback, useEffect, useLayoutEffect, useRef } from 'react'

const Ctx = createContext(null)

/** Distance from the bottom of the screen to the top of the highest fixed bar that sits at the bottom edge (chat dock, tab bar, ...):
 *  a toast is placed just above it, so it never lands on the text of those bars (「已記下 ✓」 used to cover the dock's help line). */
function barClearance() {
  let top = window.innerHeight
  for (const el of document.querySelectorAll('[data-testid=chat-dock], [data-testid=tabbar]')) {
    const r = el.getBoundingClientRect()
    if (r.height > 0 && r.bottom > window.innerHeight * 0.5 && r.top < top) top = r.top          // also a dock stacked ABOVE the tab bar
  }
  return window.innerHeight - top
}

/** In-memory mock backend. State resets on reload (POC only). */
export function StoreProvider({ initial, children }) {
  const [data, setData] = useState(initial)
  const [toast, setToast] = useState(null)

  const timer = useRef(null)
  const notify = useCallback((msg) => {
    setToast(msg)
    clearTimeout(timer.current)            // a newer toast must not be hidden by an older toast's timer
    timer.current = setTimeout(() => setToast(null), 2500)
  }, [])
  const toastEl = useRef(null)
  useLayoutEffect(() => {                                                                      // keep the toast above the bottom bars, also when they change height while it is shown
    if (!toast) return undefined
    const place = () => { if (toastEl.current) toastEl.current.style.bottom = `${Math.round(barClearance() + 12)}px` }
    place()
    window.addEventListener('resize', place)
    const t = setInterval(place, 300)
    return () => { window.removeEventListener('resize', place); clearInterval(t) }
  }, [toast])
  useEffect(() => { window.__i2pNotify = notify; return () => { delete window.__i2pNotify } }, [notify])   // automation hook: the stress detector shows a toast and checks that it covers no text
  const seq = useRef(0), order = useRef(new Map())      // order of the rows added while the page is open: 'collection:id' -> n (kept outside the rows, so nothing lists, searches or exports it)
  const list = (c) => data[c] || []
  const get = (c, id) => list(c).find((x) => String(x.id) === String(id))
  /** The row that holds the CURRENT value of a collection (a setting such as the monthly budget): the one added last while the page was open;
   *  without any, the last seed row. Where add() puts a new row (first or last) does not matter. */
  const latest = (c) => {
    const rows = list(c)
    let best = null, bn = 0
    for (const r of rows) { const n = order.current.get(`${c}:${r.id}`) || 0; if (n > bn) { best = r; bn = n } }
    return best || rows[rows.length - 1]
  }
  const add = (c, item, { append = false } = {}) => {
    let id = Date.now() % 1e9
    while (list(c).some((x) => String(x.id) === String(id)) || order.current.has(`${c}:${id}`)) id += 1       // two rows added in the same millisecond must not share an id
    const row = { id, ...item }
    order.current.set(`${c}:${row.id}`, ++seq.current)
    setData((d) => ({ ...d, [c]: append ? [...(d[c] || []), row] : [row, ...(d[c] || [])] }))
    return row
  }
  const remove = (c, id) => setData((d) => ({ ...d, [c]: (d[c] || []).filter((x) => String(x.id) !== String(id)) }))
  const clear = (c) => setData((d) => ({ ...d, [c]: [] }))
  const update = (c, id, patch) => {
    order.current.set(`${c}:${id}`, ++seq.current)              // a row that was just written holds the current value
    setData((d) => ({ ...d, [c]: (d[c] || []).map((x) => (String(x.id) === String(id) ? { ...x, ...patch } : x)) }))
  }

  return (
    <Ctx.Provider value={{ list, get, latest, add, update, remove, clear, notify }}>
      {children}
      {toast && (
        <div role="status" data-testid="toast" ref={toastEl} style={{ bottom: '1.5rem' }}
          className="fixed left-1/2 -translate-x-1/2 max-w-[calc(100vw-1.5rem)] bg-ink text-white px-4 py-2 rounded-card shadow-lg z-50 pointer-events-none">
          {toast}
        </div>
      )}
    </Ctx.Provider>
  )
}
export const useStore = () => useContext(Ctx)
