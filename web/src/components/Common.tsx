import type { ReactNode } from 'react'
import { isLive, type ApiError } from '../api/client'
import { hrefFor } from '../hooks/useRoute'

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <h1>{title}</h1>
      {children && <div className="lede">{children}</div>}
    </header>
  )
}

export function LoadError({ error }: { error: ApiError }) {
  const offline = error.status === null
  return (
    <div className="notice notice-bad" role="alert">
      <strong>{error.message}</strong>
      {offline && isLive && (
        <p>
          Start it from the repository root with{' '}
          <code>cd server &amp;&amp; uv run uvicorn gr_server.app:app --reload</code>, then reload this page.
        </p>
      )}
    </div>
  )
}

export function Loading() {
  return <p className="muted">Loading…</p>
}

export function NoExperimentLoaded() {
  return (
    <div className="empty">
      <p>No experiment is loaded.</p>
      <a className="button" href={hrefFor('experiments')}>
        Choose an experiment
      </a>
    </div>
  )
}
