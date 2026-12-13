import { useEffect, useState } from 'react'
import { api } from './api'
import type { Project } from './types'

export function useProject(id: string) {
  const [p, setP] = useState<Project>()
  const [err, setErr] = useState('')
  const [online, setOnline] = useState(true)
  useEffect(() => {
    api.getProject(id).then(setP, (e) => setErr(String(e.message)))
    return api.subscribe(id, setP, setOnline)
  }, [id])
  return { p, err, online }
}

export const pendingCheckpoint = (p: Project) => p.checkpoints.find((c) => c.status === 'pending' && !c.superseded)
