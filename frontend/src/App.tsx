import { useEffect, useState } from 'react'
import HomePage from './pages/HomePage'
import ProjectPage from './pages/ProjectPage'
import PocPage from './pages/PocPage'

// hash 路由：#/ 、#/projects/:id 、#/projects/:id/poc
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
  const m = useHash().match(/^#\/projects\/([^/]+)(\/poc)?$/)
  if (!m) return <HomePage />
  return m[2] ? <PocPage id={m[1]} /> : <ProjectPage id={m[1]} />
}
