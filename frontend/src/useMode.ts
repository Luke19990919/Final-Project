import { useEffect, useState } from 'react'
import { api } from './api'

/** 後端模式：replay＝預先錄好的 Demo，所有寫入都會被後端擋下，前端預先停用並提示。 */
export function useReplay(): boolean {
  const [replay, setReplay] = useState(false)
  useEffect(() => {
    api.getMode().then((m) => setReplay(m === 'replay'), () => {})
  }, [])
  return replay
}

export const REPLAY_TEXT = '回放模式：只能瀏覽。這是預先錄好的 Demo，不會呼叫模型，無法新建專案、送出回答或修改決定。'
