// One data client, two sources:
//   live   – GET {API_BASE}/<path> from the Python server (default; dev and full app)
//   static – GET ./data/<path>.json written by server/gr_server/export_static.py
// Pages only ever call `get(path)`, so they work unchanged in a static build.
// Anything that changes state (running the planner, editing a scene) must be
// gated on `isLive` and hidden in static mode.

export type DataMode = 'live' | 'static'

export const DATA_MODE: DataMode =
  import.meta.env.VITE_DATA_MODE === 'static' ? 'static' : 'live'

export const isLive = DATA_MODE === 'live'

const API_BASE: string = import.meta.env.VITE_API_BASE ?? '/api'

export function urlFor(path: string): string {
  const clean = path.replace(/^\/+/, '')
  return isLive
    ? `${API_BASE}/${clean}`
    : `${import.meta.env.BASE_URL}data/${clean}.json`
}

export class ApiError extends Error {
  readonly status: number | null
  constructor(message: string, status: number | null) {
    super(message)
    this.status = status
  }
}

export async function get<T>(path: string): Promise<T> {
  return request<T>(path)
}

/** POST JSON to a live-only route (`live/...`). Never available in a static build. */
export async function post<T>(path: string, body: unknown): Promise<T> {
  if (!isLive) throw new ApiError('Not available in the static snapshot.', null)
  return request<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response
  try {
    resp = await fetch(urlFor(path), init)
  } catch {
    throw new ApiError(
      isLive ? 'Cannot reach the GR Playground server.' : 'Cannot load data files.',
      null,
    )
  }
  if (!resp.ok) {
    let detail = resp.statusText
    try {
      const body = await resp.json()
      if (body && typeof body.detail === 'string') detail = body.detail
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(detail || `Request failed (${resp.status})`, resp.status)
  }
  return (await resp.json()) as T
}
