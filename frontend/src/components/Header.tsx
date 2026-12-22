import { useEffect } from 'react';
import { navigate } from '../app/navigation';
import { MobileMenu } from '../shared/MobileMenu';

const links = [
  ['features', 'Возможности'],
  ['how-it-works', 'Как это работает'],
  ['examples', 'Примеры'],
  ['faq', 'Вопросы'],
] as const;

export function Header({ demo }: { demo: boolean }) {
  // The compact landing can fit on one screen. Keep old shared fragment URLs usable.
  useEffect(() => {
    if (demo) return;
    function openLegacyLink() {
      const match = links.find(([slug]) => window.location.hash === '#' + slug);
      if (match) navigate('/' + match[0], { replace: true });
    }
    const frame = window.requestAnimationFrame(openLegacyLink);
    window.addEventListener('hashchange', openLegacyLink);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener('hashchange', openLegacyLink);
    };
  }, [demo]);

  const menu = links.map(([slug, label]) => <a key={slug} href={(demo ? '#' : '/') + slug}>{label}</a>);
  return (
    <header className="site-header" id="top">
      <div className="header-inner">
        <a className="brand" href="#top" aria-label="AdmitFlow — главная"><span className="brand-mark" aria-hidden="true">{!demo && 'A'}</span> <span>Абитуриент</span></a>
        <nav className="main-nav" aria-label="Главное меню">
          {menu}
        </nav>
        <div className="header-actions">
          <a href="/auth/login" className="button button-outline button-small">Войти</a>
          <a href="/app/forecast" className="button button-primary button-small">{demo ? 'К проверке ЕГЭ' : 'Подбор по ЕГЭ'}</a>
        </div>
        <MobileMenu>
          {menu}
          <a href="/auth/login">Войти</a>
        </MobileMenu>
      </div>
    </header>
  );
}
