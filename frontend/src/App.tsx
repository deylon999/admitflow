import { useEffect } from 'react';
import { PrivateRoute } from './app/PrivateRoute';
import { PublicRoute } from './app/PublicRoute';
import { AppShell } from './app/Shell';
import { usePathname } from './app/usePathname';
import { Unsupported } from './features/demo/Unsupported';
import { useTracked } from './features/demo/useTracked';
import { LandingPage } from './features/public/LandingPage';
import { AuthPage, EmailActionPage } from './pages/AccountPages';
import { DemoAuthPage } from './pages/AuthPages';
import { enableAccount } from './shared/account';
import { FavoritesProvider } from './features/favorites/FavoritesContext';
import './features/favorites/favorites.css';
import './features/notifications/notifications.css';
import { accountSessionEnabled } from './app/access';
import './catalog/catalog.css';
import './styles.css';
import './internal.css';
import './interface.css';

export default function App() {
  const route = usePathname();
  const routeKey = route.path;
  const pathname = routeKey.split('?')[0];
  const [tracked, onToggle] = useTracked();
  const demo = new URLSearchParams(routeKey.split('?')[1]).get('mode') === 'demo';
  const accountEnabled = accountSessionEnabled(pathname, demo);
  useEffect(() => {
    if (pathname === '/programs' || pathname.startsWith('/programs/')) return;
    enableAccount(accountEnabled);
  }, [pathname, accountEnabled]);

  if (pathname === '/') return <LandingPage demo={demo} />;
  if (pathname === '/auth/login' || pathname === '/auth/register' || pathname === '/auth/recovery') {
    const mode = pathname === '/auth/register' ? 'register' : pathname === '/auth/recovery' ? 'recovery' : 'login';
    return demo ? <Unsupported key={pathname}><DemoAuthPage mode={mode}/></Unsupported> : <AuthPage key={pathname} mode={mode}/>;
  }
  if (pathname === '/auth/verify' || pathname === '/auth/reset') return demo ? <Unsupported><p>Техническая ссылка доступна в рабочем режиме.</p></Unsupported> : <EmailActionPage key={`${pathname}:${route.version}`} reset={pathname === '/auth/reset'}/>;
  const content = pathname === '/app' || pathname.startsWith('/app/')
    ? <PrivateRoute key={pathname} path={pathname} search={routeKey.slice(pathname.length)} tracked={tracked} onToggle={onToggle} />
    : <PublicRoute path={pathname} />;
  // Catalog, university, program, EGE and private routes share one persistent sidebar.
  const favoriteActions = (pathname === '/app' && !demo) || pathname === '/app/favorites' || pathname === '/programs' || pathname.startsWith('/programs/');
  return <AppShell path={pathname}><FavoritesProvider active={favoriteActions}>{content}</FavoritesProvider></AppShell>;
}
