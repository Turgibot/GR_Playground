import type { ReactNode } from 'react'
import { DATA_MODE } from '../api/client'
import { hrefFor, type Route } from '../hooks/useRoute'
import { useAppState } from '../appState'
import { ChartIcon, ChevronIcon, CompareIcon, FlaskIcon, HomeIcon, PlayIcon } from './Icons'

type Props = {
  route: Route
  collapsed: boolean
  onToggle: () => void
  /** Called when a page link is followed (used to fold the sidebar on phones). */
  onNavigate: () => void
}

const ITEMS: { route: Route; label: string; icon: ReactNode }[] = [
  { route: 'home', label: 'Home', icon: <HomeIcon /> },
  { route: 'experiments', label: 'Experiments', icon: <FlaskIcon /> },
  { route: 'results', label: 'Results', icon: <ChartIcon /> },
  { route: 'compare', label: 'Compare', icon: <CompareIcon /> },
]

export function Sidebar({ route, collapsed, onToggle, onNavigate }: Props) {
  const { experiments, experimentId, loadExperiment } = useAppState()

  return (
    <aside className="sidebar" data-collapsed={collapsed} aria-label="Options">
      <div className="sidebar-head">
        <a className="brand" href={hrefFor('home')} title="GR Playground">
          <img src={`${import.meta.env.BASE_URL}favicon.svg`} alt="" width="28" height="28" />
          {!collapsed && <span>GR Playground</span>}
        </a>
        <button
          type="button"
          className="icon-button"
          onClick={onToggle}
          aria-expanded={!collapsed}
          aria-controls="sidebar-nav"
          title={collapsed ? 'Expand options' : 'Collapse options'}
        >
          <ChevronIcon flipped={collapsed} />
          <span className="sr-only">{collapsed ? 'Expand options' : 'Collapse options'}</span>
        </button>
      </div>

      <nav id="sidebar-nav">
        <ul>
          {ITEMS.map((item) => (
            <li key={item.route}>
              <a
                href={hrefFor(item.route)}
                className="nav-link"
                aria-current={route === item.route ? 'page' : undefined}
                title={collapsed ? item.label : undefined}
                onClick={onNavigate}
              >
                {item.icon}
                {!collapsed && <span>{item.label}</span>}
              </a>

              {item.route === 'experiments' && !collapsed && (
                <div className="nav-extra">
                  <label htmlFor="experiment-select">Loaded experiment</label>
                  <select
                    id="experiment-select"
                    value={experimentId ?? ''}
                    disabled={!experiments.data}
                    onChange={(e) => loadExperiment(e.target.value || null)}
                  >
                    <option value="">
                      {experiments.loading
                        ? 'Loading…'
                        : experiments.error
                          ? 'Unavailable'
                          : 'None'}
                    </option>
                    {experiments.data?.map((exp) => (
                      <option key={exp.id} value={exp.id}>
                        {exp.id}
                      </option>
                    ))}
                  </select>
                  <a
                    className="button sim-button"
                    href={experimentId ? hrefFor('simulation') : undefined}
                    role="link"
                    aria-disabled={!experimentId}
                    aria-current={route === 'simulation' ? 'page' : undefined}
                    title={experimentId ? `Open the ${experimentId} simulation` : 'Load an experiment first'}
                    onClick={experimentId ? onNavigate : undefined}
                  >
                    <PlayIcon />
                    <span>Simulation</span>
                  </a>
                </div>
              )}
            </li>
          ))}
        </ul>
      </nav>

      <div className="sidebar-foot" title={DATA_MODE === 'live' ? 'Data comes from the server' : 'Data comes from exported files'}>
        <span className={`dot ${experiments.error ? 'dot-bad' : 'dot-ok'}`} aria-hidden="true" />
        {!collapsed && (
          <span>
            {DATA_MODE === 'live' ? 'Live' : 'Static snapshot'}
            {experiments.error && DATA_MODE === 'live' ? ' · server offline' : ''}
          </span>
        )}
      </div>
    </aside>
  )
}
