import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './console/index.css'
import Root from './console/Root'

/*
 * Entry point for the console.
 *
 * Mounts and nothing else. The component it mounts lives in console/Root.jsx,
 * because a file that both defines a component and runs a side effect breaks
 * fast refresh.
 */
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
