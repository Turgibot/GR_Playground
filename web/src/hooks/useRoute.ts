import { useEffect, useState } from 'react'

// Hash routing (#/results) so the static build needs no server-side rewrites.
export const ROUTES = ['home', 'experiments', 'simulation', 'results', 'compare'] as const
export type Route = (typeof ROUTES)[number]

function parse(): Route {
  const head = window.location.hash.replace(/^#\/?/, '').split('/')[0]
  return (ROUTES as readonly string[]).includes(head) ? (head as Route) : 'home'
}

export function hrefFor(route: Route): string {
  return route === 'home' ? '#/' : `#/${route}`
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(parse)
  useEffect(() => {
    const onChange = () => {
      setRoute(parse())
      document.querySelector('main')?.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
