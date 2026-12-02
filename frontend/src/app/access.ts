export const accountPaths = ['/app/profile', '/app/settings'] as const;
const accountPathSet = new Set<string>(accountPaths);
const authFallback = '/app/profile';

export type RouteAccess = 'public' | 'guest' | 'account' | 'auth';

export function routeAccess(path: string): RouteAccess {
  if (requiresAccount(path)) return 'account';
  if (path.startsWith('/auth/')) return 'auth';
  if (path === '/app' || path.startsWith('/app/')) return 'guest';
  return 'public';
}

/** Account-only routes never inherit demo mode; demo content is not an access grant. */
export function requiresAccount(path: string): boolean {
  return accountPathSet.has(path);
}

/** Account restoration is needed inside the app and on live auth screens. */
export function accountSessionEnabled(path: string, demo: boolean): boolean {
  if (path === '/app' || path.startsWith('/app/')) return true;
  if (path.startsWith('/auth/')) return !demo;
  return false;
}

export function loginHref(path: string, search = ''): string {
  const params = new URLSearchParams(search);
  params.delete('mode');
  const query = params.toString();
  return '/auth/login?next=' + encodeURIComponent(path + (query ? '?' + query : ''));
}

/** Only same-origin application paths are valid post-login targets. */
export function safeReturnPath(value: string | null | undefined, origin: string): string {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.includes('\\')
      || value.includes('\r') || value.includes('\n')) return authFallback;
  try {
    const base = new URL(origin);
    const target = new URL(value, base);
    if (target.origin !== base.origin || target.pathname === '/auth' || target.pathname.startsWith('/auth/'))
      return authFallback;
    return target.pathname + target.search + target.hash;
  } catch {
    return authFallback;
  }
}
