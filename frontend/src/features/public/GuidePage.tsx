import { RouteLink } from '../../app/RouteLink';
import { Icon } from '../../components/Icons';
import { PageTitle } from '../../shared/UI';

const tools = [
  ['compass', 'Подбор по ЕГЭ', 'Проверить баллы по каждому предмету и узнать, какие требования выполнены.', '/app/forecast'],
  ['cap', 'Вузы', 'Найти университет, проверить аккредитацию и открыть его программы.', '/universities'],
  ['layers', 'Направления', 'Выбрать предметы, регион, форму обучения и финансирование.', '/programs'],
  ['compare', 'Сравнение', 'Сопоставить условия приёма для двух, трёх или четырёх программ.', '/app/compare'],
  ['list', 'Конкурсные списки', 'Посмотреть места, согласия и распределение баллов в конкурсе.', '/app/competitions'],
  ['heart', 'Мои направления', 'Подтвердить свою запись и следить за позицией в списке.', '/app/watchlist'],
] as const;

const samples = [
  ['list', 'Конкурс РТУ МИРЭА', 'Открыть архивный список по информационной безопасности за 2026 год и примерить свои баллы.', '/app/competitions/psh-75718'],
  ['layers', 'Программная инженерия', 'Найти программы по коду 09.03.04 и сравнить бюджетные места.', '/programs?q=09.03.04&funding=budget'],
  ['compass', 'Математика и информатика', 'Посмотреть направления, где учитывают эти предметы ЕГЭ.', '/programs?subjects=math&subjects=informatics'],
  ['cap', 'Вузы Москвы', 'Открыть каталог с выбранным регионом и перейти к программам вуза.', '/universities?region=Москва'],
] as const;

export function GuidePage({ examples = false }: { examples?: boolean }) {
  return <>
    <PageTitle title={examples ? 'Примеры подбора и конкурсов' : 'Возможности AdmitFlow'} />
    <nav className="af-guide" aria-label={examples ? 'Примеры' : 'Инструменты поступления'}>
      {(examples ? samples : tools).map(([icon, title, description, href]) =>
        <RouteLink key={href} to={href}>
          <Icon name={icon} />
          <div><strong>{title}</strong><p>{description}</p></div>
          <Icon name="next" size={18} />
        </RouteLink>)}
    </nav>
  </>;
}
