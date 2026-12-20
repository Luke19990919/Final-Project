import '@fontsource/manrope/latin-700.css'
import '@fontsource/manrope/latin-800.css'
import '@fontsource/noto-sans-tc/500.css'
import '@fontsource/noto-sans-tc/700.css'
import '@fontsource/noto-sans-tc/800.css'
import '../../../design/prodvigator_0to1/tokens.css'
import './next.css'
import StartPage from './StartPage'
import Workspace from './Workspace'

/** #/next 與 #/next/projects/:id[/:section]：新介面（舊介面仍在 #/ 與 #/projects/:id） */
export default function NextApp({ hash }: { hash: string }) {
  const m = hash.match(/^#\/next\/projects\/([^/]+)(?:\/([a-z]+))?$/)
  if (m) return <Workspace key={m[1]} id={m[1]} section={m[2]} />
  return <StartPage />
}
