import type { ReactNode } from 'react'

export default function AppBar({ crumb, children }: { crumb?: ReactNode; children?: ReactNode }) {
  return (
    <header className="appbar">
      <a className="logo" href="#/classic"><b />Idea→POC</a>
      {crumb && <span className="crumb">／ {crumb}</span>}
      <div className="spacer" />
      {children}
    </header>
  )
}
