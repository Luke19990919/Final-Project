import React, { createContext, useContext, useState, useCallback, useRef } from 'react'

const Ctx = createContext(null)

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
  const list = (c) => data[c] || []
  const get = (c, id) => list(c).find((x) => String(x.id) === String(id))
  const add = (c, item, { append = false } = {}) => {
    const row = { id: Date.now() % 1e9, ...item }
    setData((d) => ({ ...d, [c]: append ? [...(d[c] || []), row] : [row, ...(d[c] || [])] }))
    return row
  }
  const remove = (c, id) => setData((d) => ({ ...d, [c]: (d[c] || []).filter((x) => String(x.id) !== String(id)) }))
  const clear = (c) => setData((d) => ({ ...d, [c]: [] }))
  const update = (c, id, patch) =>
    setData((d) => ({ ...d, [c]: (d[c] || []).map((x) => (String(x.id) === String(id) ? { ...x, ...patch } : x)) }))

  return (
    <Ctx.Provider value={{ list, get, add, update, remove, clear, notify }}>
      {children}
      {toast && (
        <div role="status" data-testid="toast"
          className="fixed bottom-6 left-1/2 -translate-x-1/2 bg-ink text-white px-4 py-2 rounded-card shadow-lg z-50">
          {toast}
        </div>
      )}
    </Ctx.Provider>
  )
}
export const useStore = () => useContext(Ctx)
