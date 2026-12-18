import { Icon } from '../../components/Icons';
import { ResourceState } from '../../shared/ResourceState';
import { useResource } from '../../shared/resource';
import { coverage } from '../coverage/decode';

const links = [
  ['/universities', 'Каталог вузов', 'Публичный справочник и происхождение данных.', 'blue'],
  ['/programs', 'Каталог программ', 'Опубликованные программы и требования вузов.', 'lime'],
  ['/app/competitions', 'Конкурсные списки', 'Архив и свежие опубликованные снимки.', 'red'],
  ['/app/watchlist', 'Мои направления', 'Подтверждённые гостевые подписки.', 'violet'],
] as const;

function CoverageStrip() {
  const resource = useResource('coverage', coverage);
  const data = resource.data;
  return <section className="container" aria-label="Подтверждённое покрытие">
    <ResourceState {...resource}>{data && <div className="stats-strip">
      {[
        ['Вузов в справочнике', data.catalogUniversities],
        ['Источников зарегистрировано', data.registeredSources],
        ['Свежих групп', data.freshGroups],
        ['Групп с архивным списком', data.archiveImportedGroups],
      ].map(([label, total]) => <div className="stat" key={label}><strong>{total}</strong><span>{label}</span></div>)}
    </div>}</ResourceState>
  </section>;
}

export function LiveLanding() {
  return <main>
    <section className="hero container" aria-labelledby="hero-title">
      <div className="hero-copy">
        <h1 id="hero-title">Найдите направление<br /> <span>по своим баллам</span></h1>
        <p>Проверяйте опубликованные требования ЕГЭ и открывайте доступные конкурсные списки.</p>
        <div className="hero-actions">
          <a href="/app/forecast" className="button button-primary">Перейти к подбору <Icon name="arrow" size={16} /></a>
          <a href="/how-it-works" className="button button-outline">Как это работает</a>
        </div>
      </div>
      <div className="hero-art">
        <span className="hero-shape hero-lime" /><span className="hero-shape hero-red" /><span className="hero-shape hero-purple" />
        <article className="forecast-card" aria-label="Проверка требований">
          <div className="forecast-heading"><span className="forecast-icon"><Icon name="cap" size={27} /></span>
            <div><strong>Проверка требований ЕГЭ</strong><span>По опубликованным данным вузов</span></div></div>
          <p>Укажите свои баллы и кампанию. Если сведений недостаточно, результат останется неизвестным.</p>
          <div className="forecast-position"><span className="metric-label">Прогноз поступления</span><strong>Пока недоступен</strong></div>
        </article>
      </div>
    </section>
    <CoverageStrip />
    <section className="features container section" id="features">
      <h2>Что доступно в AdmitFlow</h2>
      <div className="features-grid">{links.map(([href, title, description, tone]) =>
        <article className={`feature-card feature-${tone}`} key={href}><h3><a href={href}>{title}</a></h3><p>{description}</p></article>)}</div>
    </section>
    <section className="problems container section" id="how-it-works">
      <h2>Как проверяются баллы</h2>
      <p>В сервисе сверяются предметы и минимумы выбранной программы. Решение о зачислении принимает приёмная комиссия.</p>
      <a href="/how-it-works">Открыть методику ↗</a>
    </section>
    <section className="competition container" id="examples">
      <div className="competition-copy"><h2>Опубликованные списки</h2><p>Свежесть источников зависит от кампании и конкретного вуза.</p></div>
      <a href="/app/competitions" className="button button-primary">Открыть списки <Icon name="arrow" size={16} /></a>
    </section>
    <section className="faq container" id="faq">
      <h2>Частые вопросы</h2><a href="/faq">Открыть справку ↗</a>
    </section>
    <section className="final-cta">
      <div className="cta-copy"><h2>Проверьте требования ЕГЭ</h2><p>Выберите кампанию и введите баллы.</p></div>
      <a className="button button-inverse" href="/app/forecast">Перейти к подбору <Icon name="arrow" size={18} /></a>
      <span className="cta-purple" /><span className="cta-ring" />
    </section>
  </main>;
}
