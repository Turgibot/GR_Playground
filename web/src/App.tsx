import { Sidebar } from './components/Sidebar'
import { usePersistentState } from './hooks/usePersistentState'
import { useRoute } from './hooks/useRoute'
import { Compare } from './pages/Compare'
import { Experiments } from './pages/Experiments'
import { Home } from './pages/Home'
import { Results } from './pages/Results'
import { Simulation } from './pages/Simulation'
import { AppStateProvider } from './AppStateProvider'

const isNarrow = () => window.matchMedia('(max-width: 760px)').matches

export default function App() {
  const route = useRoute()
  // First visit: open on wide screens, folded on phones. After that, the user's last choice.
  const [collapsed, setCollapsed] = usePersistentState('sidebar.collapsed', isNarrow())

  return (
    <AppStateProvider>
      <div className="app" data-sidebar-collapsed={collapsed}>
        <Sidebar
          route={route}
          collapsed={collapsed}
          onToggle={() => setCollapsed(!collapsed)}
          onNavigate={() => isNarrow() && setCollapsed(true)}
        />
        {!collapsed && <div className="backdrop" onClick={() => setCollapsed(true)} aria-hidden="true" />}
        <main>
          {route === 'home' && <Home />}
          {route === 'experiments' && <Experiments />}
          {route === 'simulation' && <Simulation />}
          {route === 'results' && <Results />}
          {route === 'compare' && <Compare />}
        </main>
      </div>
    </AppStateProvider>
  )
}
