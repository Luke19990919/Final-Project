import { usingMock } from './index'

/** 後端回傳的 /api/... 路徑（例：驗收截圖）接上後端 origin；其他原樣。 */
export function assetUrl(path: string): string {
  if (usingMock || !path.startsWith('/api/')) return path
  const base = (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://127.0.0.1:8000/api'
  return new URL(path, base).toString()
}
