import { MobileMenu } from '../shared/MobileMenu';

const links = [
  ['#features', 'Возможности'],
  ['#how-it-works', 'Как это работает'],
  ['#examples', 'Примеры'],
  ['#faq', 'Вопросы'],
];

export function Header({ demo }: { demo: boolean }) {
  return (
    <header className="site-header" id="top">
      <div className="header-inner">
        <a className="brand" href="#top" aria-label="AdmitFlow — главная"><span className="brand-mark"/> <span>Абитуриент</span></a>
        <nav className="main-nav" aria-label="Главное меню">
          {links.map(([href, label]) => <a key={href} href={href}>{label}</a>)}
        </nav>
        <div className="header-actions">
          <a href="/auth/login" className="button button-outline button-small">Войти</a>
          <a href="/app/forecast" className="button button-primary button-small">{demo ? 'К проверке ЕГЭ' : 'Проверить требования ЕГЭ'}</a>
        </div>
        <MobileMenu>
          {links.map(([href, label]) => <a key={href} href={href}>{label}</a>)}
          <a href="/auth/login">Войти</a>
        </MobileMenu>
      </div>
    </header>
  );
}
