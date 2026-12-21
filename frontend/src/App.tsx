import { useEffect, useState } from 'react'
import HomePage from './pages/HomePage'
import ProjectPage from './pages/ProjectPage'
import PocPage from './pages/PocPage'
import NextApp from './next/NextApp'

// hash 路由：新介面＝#/（首頁）與 #/next/projects/:id[/:section]（也接受 #/next）；
// 舊介面備援＝#/classic（首頁）、#/projects/:id、#/projects/:id/poc（POC 頁兩邊共用）
function useHash() {
  const [h, setH] = useState(location.hash)
  useEffect(() => {
    const f = () => setH(location.hash)
    addEventListener('hashchange', f)
    return () => removeEventListener('hashchange', f)
  }, [])
  return h
}

export default function App() {
  const hash = useHash()
  if (hash.startsWith('#/next')) return <NextApp hash={hash} />
  const m = hash.match(/^#\/projects\/([^/]+)(\/poc)?$/)
  if (!m) return hash === '#/classic' ? <HomePage /> : <NextApp hash="#/next" />
  return m[2] ? <PocPage id={m[1]} /> : <ProjectPage id={m[1]} />
}
