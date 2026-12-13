import type { Api } from './client'
import { httpApi } from './http'
import { mockApi } from './mock'

// 預設用 mock（Demo 隨時能跑）。接真後端：VITE_API=http（可用 VITE_API_BASE 改網址，預設 http://127.0.0.1:8000/api）
//   例：VITE_API=http npm run dev
export const api: Api = import.meta.env.VITE_API === 'http' ? httpApi : mockApi
export const usingMock = import.meta.env.VITE_API !== 'http'
