/**
 * Which top-level nav item a pathname belongs to (issue #165's horizontal
 * `Nav` in `App.tsx`), so the current item can be marked `isActive`.
 *
 * Matches `/risk` exactly or `/risk/...` — NOT a bare `startsWith('/risk')`,
 * which would wrongly claim a hypothetical `/risky-business` route.
 */
export type NavSection = 'risk' | 'traces' | 'sources';

export function navSectionFor(pathname: string): NavSection {
  if (pathname === '/sources' || pathname.startsWith('/sources/')) return 'sources';
  return pathname === '/risk' || pathname.startsWith('/risk/') ? 'risk' : 'traces';
}
