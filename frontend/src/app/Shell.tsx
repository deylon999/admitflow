import type { ReactNode } from 'react';
import { localDemo } from './localDemo';
import { RouteLink } from './RouteLink';
import { MobileMenu } from '../shared/MobileMenu';
import { Icon } from '../components/Icons';

const navigation = [
  { to: '/app', icon: 'home', label: 'Обзор' },
  { to: '/app/forecast', icon: 'compass', label: 'Подбор по ЕГЭ' },
  { to: '/universities', icon: 'cap', label: 'Вузы' },
  { to: '/programs', icon: 'layers', label: 'Направления' },
  { to: '/app/favorites', icon: 'star', label: 'Избранное' },
  { to: '/app/watchlist', icon: 'heart', label: 'Мои направления' },
  { to: '/app/competitions', icon: 'list', label: 'Конкурсные списки' },
  { to: '/app/compare', icon: 'compare', label: 'Сравнение' },
  { to: '/ege-analytics', icon: 'chart', label: 'Аналитика ЕГЭ' },
  { to: '/app/history', icon: 'clock', label: 'История' },
  ...(localDemo ? [] : [{ to: '/app/notifications', icon: 'bell' as const, label: 'Уведомления' }]),
  { to: '/app/settings', icon: 'settings', label: 'Настройки' },
] as const;

const active = (path: string, to: string) => path === to || (to !== '/app' && path.startsWith(to + '/'));

function Brand() {
  return (
    <RouteLink className="af-brand" to="/">
      <span className="af-brand__mark">A</span>
      <strong>Абитуриент</strong>
    </RouteLink>
  );
}

function AppHeader({ path }: { path: string }) {
  return (
    <header className="af-app-header">
      <Brand />
      <div className="af-app-header__links">
        <RouteLink to="/how-it-works">Как это работает</RouteLink>
      </div>
      <div className="af-app-header__right">
        {!localDemo && <RouteLink to="/app/notifications" aria-label="Уведомления" className="af-header-icon"><Icon name="bell" size={18} /></RouteLink>}
        <RouteLink to="/app/profile" aria-label="Профиль" className="af-avatar"><Icon name="profile" size={19} /></RouteLink>
        <MobileMenu key={path}>
          {navigation.map(item => (
            <RouteLink to={item.to} key={item.to} aria-current={active(path, item.to) ? 'page' : undefined}>
              {item.label}
            </RouteLink>
          ))}
          <RouteLink to="/how-it-works">Как это работает</RouteLink>
          <RouteLink to="/faq">Частые вопросы</RouteLink>
        </MobileMenu>
      </div>
    </header>
  );
}

export function AppShell({ path, children }: { path: string; children: ReactNode }) {
  return (
    <div className="af-app">
      <AppHeader path={path} />
      <div className="af-app-layout">
        <aside className="af-sidebar" aria-label="Меню приложения">
          <nav className="af-sidebar__nav">
            {navigation.map(item => (
              <RouteLink
                to={item.to}
                aria-current={active(path, item.to) ? 'page' : undefined}
                className={`af-sidebar__link ${active(path, item.to) ? 'is-active' : ''}`}
                key={item.to}
              >
                <span aria-hidden="true"><Icon name={item.icon} size={18} /></span>
                {item.label}
              </RouteLink>
            ))}
          </nav>
        </aside>
        <main className="af-main">
          <div className="af-main__inner">{children}</div>

        </main>
      </div>
      <nav className="af-mobile-nav" aria-label="Мобильная навигация">
        {navigation.slice(0, 5).map(item => (
          <RouteLink to={item.to} key={item.to} aria-current={active(path, item.to) ? 'page' : undefined} className={active(path, item.to) ? 'is-active' : ''}>
            <span aria-hidden="true"><Icon name={item.icon} size={19} /></span>
            <small>{item.to === '/programs' ? 'Программы' : item.to === '/app/forecast' ? 'Подбор' : item.label}</small>
          </RouteLink>
        ))}
      </nav>
    </div>
  );
}

