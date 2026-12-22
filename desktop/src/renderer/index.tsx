import { createRoot } from 'react-dom/client'
import { App } from './App'
import { desktopBridge } from './bridge'
import './styles.css'
window.deepclaw = desktopBridge
createRoot(document.getElementById('root')!).render(<App />)
