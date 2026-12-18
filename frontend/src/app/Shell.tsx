import type { ReactNode } from 'react';
import { RouteLink } from './RouteLink';
import { MobileMenu } from '../shared/MobileMenu';

const navigation = [
  { to: '/app', icon: '▦', label: 'Обзор' },
  { to: '/app/forecast', icon: '◇', label: 'Подбор по ЕГЭ' },
  { to: '/universities', icon: '▥', label: 'Вузы' },
  { to: '/programs', icon: '▤', label: 'Направления' },
  { to: '/app/favorites', icon: '★', label: 'Избранное' },
  { to: '/app/watchlist', icon: '♡', label: 'Мои направления' },
  { to: '/app/competitions', icon: '☷', label: 'Конкурсные списки' },
  { to: '/app/compare', icon: '⇄', label: 'Сравнение' },
  { to: '/ege-analytics', icon: '▥', label: 'Аналитика ЕГЭ' },
  { to: '/app/history', icon: '◷', label: 'История' },
  { to: '/app/notifications', icon: '♧', label: 'Уведомления' },
  { to: '/app/settings', icon: '⚙', label: 'Настройки' },
];

function Brand() {
  return (
    <RouteLink className="af-brand" to="/">
      <span className="af-brand__mark">A</span>
      <strong>Абитуриент</strong>
    </RouteLink>
  );
}

function AppHeader({ path }: { path: string }) {
  const catalog = path.startsWith('/universities') || path.startsWith('/programs');
  return (
    <header className="af-app-header">
      <Brand />
      <div className="af-app-header__links">
        <RouteLink to="/universities">Вузы</RouteLink>
        <RouteLink to="/ege-analytics">ЕГЭ и проходные</RouteLink>
        <RouteLink to="/how-it-works">Как это работает</RouteLink>
      </div>
      <div className="af-app-header__right">
        <span className="af-campaign">{catalog ? 'КАТАЛОГ' : 'ПРИЁМ'}</span>
        <RouteLink to="/app/notifications" aria-label="Уведомления" className="af-header-icon">♧</RouteLink>
        <RouteLink to="/app/profile" aria-label="Профиль" className="af-avatar">А</RouteLink>
        <MobileMenu key={path}>
          {navigation.map(item => (
            <RouteLink to={item.to} key={item.to} aria-current={path === item.to ? 'page' : undefined}>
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
          <div className="af-sidebar__caption">НАВИГАЦИЯ</div>
          <nav className="af-sidebar__nav">
            {navigation.map(item => (
              <RouteLink
                to={item.to}
                aria-current={path === item.to ? 'page' : undefined}
                className={`af-sidebar__link ${path === item.to || (item.to !== '/app' && path.startsWith(item.to + '/')) ? 'is-active' : ''}`}
                key={item.to}
              >
                <span aria-hidden="true">{item.icon}</span>
                {item.label}
              </RouteLink>
            ))}
          </nav>
          <div className="af-sidebar__help">
            <b>Не уверен в выборе?</b>
            <p>Сравни опубликованные требования и условия приёма.</p>
            <RouteLink to="/app/compare">Сравнить варианты ↗</RouteLink>
          </div>
        </aside>
        <main className="af-main">
          <div className="af-main__inner">{children}</div>

        </main>
      </div>
      <nav className="af-mobile-nav" aria-label="Мобильная навигация">
        {navigation.slice(0, 6).map(item => (
          <RouteLink to={item.to} key={item.to} className={path === item.to ? 'is-active' : ''}>
            <span aria-hidden="true">{item.icon}</span>
            <small>{item.label.split(' ')[0]}</small>
          </RouteLink>
        ))}
      </nav>
    </div>
  );
}

