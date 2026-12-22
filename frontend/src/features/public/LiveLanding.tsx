import { Icon } from '../../components/Icons';
import { ResourceState } from '../../shared/ResourceState';
import { useResource } from '../../shared/resource';
import { coverage } from '../coverage/decode';

const links = [
  ['/universities', 'Каталог вузов', 'Поиск по названию и региону', 'cap'],
  ['/programs', 'Каталог программ', 'Предметы, места и условия приёма', 'layers'],
  ['/app/competitions', 'Конкурсные списки', 'Текущие и архивные списки', 'list'],
  ['/app/watchlist', 'Мои направления', 'Подписки и позиции в списках', 'heart'],
] as const;

function CoverageStrip() {
  const resource = useResource('coverage', coverage);
  const data = resource.data;
  return <section className="container" aria-label="Подтверждённое покрытие">
    <ResourceState {...resource}>{data && <div className="stats-strip">
      {[
        ['Вузов в справочнике', data.catalogUniversities],
        ['Источников', data.registeredSources],
        ['Групп со свежими данными', data.freshGroups],
        ['Групп с архивным списком', data.archiveImportedGroups],
      ].map(([label, total]) => <div className="stat" key={label}><strong>{Number(total).toLocaleString('ru-RU')}</strong><span>{label}</span></div>)}
    </div>}</ResourceState>
  </section>;
}

export function LiveLanding() {
  return <main className="af-landing">
    <section className="af-intro container" aria-labelledby="hero-title">
      <div>
        <h1 id="hero-title">Найдите направление <span>по своим баллам</span></h1>
        <p>Сравните свои баллы ЕГЭ с требованиями вузов.</p>
        <a href="/app/forecast" className="button button-primary">Перейти к подбору <Icon name="arrow" size={17} /></a>
      </div>
      <nav id="features" aria-label="Разделы сервиса">
        {links.map(([href, title, description, icon]) => <a key={href} href={href}>
          <Icon name={icon} size={21} /><div><strong>{title}</strong><span>{description}</span></div><Icon name="next" size={17} />
        </a>)}
      </nav>
    </section>
    <CoverageStrip />
    <section className="problems container section" id="how-it-works">
      <h2>Как проверяются баллы</h2>
      <p>Сверяем предметы и минимальные баллы по каждому экзамену. Решение о зачислении принимает приёмная комиссия.</p>
      <a href="/how-it-works">Открыть методику ↗</a>
    </section>
    <section className="competition container" id="examples">
      <div className="competition-copy"><h2>Опубликованные списки</h2><p>Свежесть источников зависит от кампании и конкретного вуза.</p></div>
      <a href="/app/competitions" className="button button-primary">Открыть списки <Icon name="arrow" size={16} /></a>
    </section>
    <section className="faq container" id="faq">
      <h2>Частые вопросы</h2><a href="/faq">Открыть справку ↗</a>
    </section>
  </main>;
}
