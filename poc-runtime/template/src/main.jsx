import React from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import './index.css'
import './generated/theme.css'
import App from './generated/App.jsx'
import { StoreProvider } from './lib/store.jsx'
import mock from './generated/mock.json'

// HashRouter: works from any static path, no server rewrite needed.
createRoot(document.getElementById('root')).render(
  <StoreProvider initial={mock}>
    <HashRouter>
      <App />
    </HashRouter>
  </StoreProvider>
)
