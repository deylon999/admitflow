import { RouteLink } from '../app/RouteLink';
import { FavoriteButton } from '../features/favorites/FavoriteButton';
import { Surface } from '../shared/UI';
import type { CatalogPage, CatalogProgram, ExamRequirements, ExamTest, Provenance, University } from './types';

export const unknown = 'Нет данных';
export const formName = (value: string | null) => ({ 'full-time': 'Очная', 'part-time': 'Очно-заочная', mixed: 'Смешанная' }[value ?? ''] ?? unknown);
export const fundingName = (value: string | null) => ({ budget: 'Бюджет', contract: 'Платное', paid: 'Платное' }[value ?? ''] ?? unknown);
export const seatText = (value: number | null) => value === null ? unknown : `${value} мест`;
export const universityPath = (id: string) => `/universities/${encodeURIComponent(id)}`;
export const programPath = (id: string) => `/programs/${encodeURIComponent(id)}`;

export function SourceNote({ source }: { source: Provenance }) {
  const date = new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(source.verifiedAt));
  return <p className="af-caption af-catalog-source">
    <a href={source.url} target="_blank" rel="noreferrer">Источник ↗</a>
    {' · '}{source.kind === 'archive' ? 'Архив' : source.kind === 'admissions' ? 'Документ о приёме' : source.kind === 'accreditation' ? 'Реестр аккредитации Рособрнадзора' : `Мониторинг ${source.edition}`}
    {' · '}Проверено: <time dateTime={source.verifiedAt}>{date}</time>
  </p>;
}

export { ResourceState } from '../shared/ResourceState';

export const universityTitle = (university: University) => university.displayName ?? university.legalName;
export function branchDescription(university: University) {
  if (!university.isBranch) return 'Образовательная организация';
  const branch = university.branchInfo;
  return ['Филиал', branch?.parentUniversityName, branch?.city].filter(Boolean).join(' · ');
}

export function CatalogCard({ university, program, favorites }: { university?: University; program?: CatalogProgram; favorites?: boolean }) {
  const name = program?.universityName ?? (university ? universityTitle(university) : '');
  const href = program ? programPath(program.id) : universityPath(university!.id);
  return <article className={`af-program-card af-catalog-card${program ? '' : ' af-university-card'}`}>
    <div className="af-program-card__logo af-program-card__logo--blue">{name.slice(0, 2)}</div>
    <div className="af-program-card__main">
      <div className="af-program-card__university">
        {program ? <RouteLink to={universityPath(program.universityId)}>{name}</RouteLink> : 'Университет'}
        <span> · {program?.region ?? university?.region}</span>
      </div>
      <h3><RouteLink to={href} tabIndex={program ? undefined : 0} title={program ? undefined : university?.legalName}>{program?.title ?? name}</RouteLink></h3>
      <p>{program ? `${program.code ?? unknown} · ${fundingName(program.funding)} · ${seatText(program.seats)}` : branchDescription(university!)}</p>
    </div>
    <div className="af-program-card__stats">
      <span>{program ? 'КАМПАНИЯ' : university?.provenance.kind === 'accreditation' ? 'ИСТОЧНИК' : 'РЕДАКЦИЯ'}</span>
      <strong>{program?.year ?? (university?.provenance.kind === 'accreditation' ? 'Реестр' : university?.provenance.edition)}</strong>
      <small>{program ? formName(program.studyForm) : university?.accreditation ? 'Аккредитация действует' : 'Мониторинг'}</small>
    </div>
    <div className="af-program-card__actions">
      {favorites && program && <FavoriteButton program={program} />}
      <RouteLink to={href} className="af-small-link" tabIndex={program ? undefined : 0}>{program ? 'Направление ↗' : 'Университет ↗'}</RouteLink>
    </div>
  </article>;
}

export function AccreditationNote({ university }: { university: University }) {
  const value = university.accreditation;
  const date = (iso: string) => new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(iso));
  if (university.isBranch) return null;
  if (!value) return <Surface title="Государственная аккредитация" className="af-accreditation">
    <p>Организация не сопоставлена с действующей аккредитацией бакалавриата или специалитета в реестре Рособрнадзора. Это может означать и отсутствие аккредитации, и переименование, которое не удалось сопоставить автоматически.</p>
  </Surface>;
  return <Surface title="Государственная аккредитация" className="af-accreditation">
    <div className="af-info-row"><span>Статус в реестре</span><b>Действует</b></div>
    <div className="af-info-row"><span>Аккредитованных программ</span><b>бакалавриат {value.bachelorPrograms} · специалитет {value.specialistPrograms}</b></div>
    {value.branchesWithPrograms > 0 && <div className="af-info-row"><span>Филиалов с программами</span><b>{value.branchesWithPrograms}</b></div>}
    <div className="af-info-row"><span>ОГРН</span><b>{value.ogrn}</b></div>
    {value.departmental && <p className="af-caption">По названию это ведомственный вуз: приём обычно идёт через отбор ведомства, а не только по общим спискам.</p>}
    <p className="af-caption af-catalog-source"><a href={value.sourceUrl} target="_blank" rel="noreferrer">Реестр Рособрнадзора ↗</a>{' · '}Данные на <time dateTime={value.datasetDate}>{date(value.datasetDate)}</time></p>
  </Surface>;
}

export function Pagination({ page, offset, onOffset }: {
  page: CatalogPage<unknown>; offset: number; onOffset: (value: number) => void;
}) {
  if (page.total <= 12 && offset === 0) return null;
  return <nav className="af-catalog-pagination" aria-label="Страницы каталога">
    <button type="button" className="af-action af-action--outline" disabled={offset === 0} onClick={() => onOffset(Math.max(0, offset - 12))}>Назад</button>
    <span aria-live="polite">{Math.min(offset + 1, page.total)}–{Math.min(offset + page.items.length, page.total)} из {page.total}</span>
    <button type="button" className="af-action af-action--outline" disabled={page.nextOffset === null} onClick={() => onOffset(page.nextOffset!)}>Далее</button>
  </nav>;
}

const day = (value: string) => new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(value));

function ExamCard({ test }: { test: ExamTest }) {
  return <Surface tone="soft">
    <span className="af-eyebrow">{test.options.length > 1 ? `ИСПЫТАНИЕ ${test.position} · НА ВЫБОР` : `ИСПЫТАНИЕ ${test.position}`}</span>
    {test.options.map((option, index) => <div className="af-info-row" key={option.subject}>
      <span>{index ? 'или ' : ''}{option.title}</span>
      <b>{option.minScore === null ? 'минимум не подтверждён' : `от ${option.minScore}`}</b>
    </div>)}
  </Surface>;
}

export function ExamRequirementsView({ exams }: { exams: ExamRequirements }) {
  const extra = exams.additionalTests;
  return <>
    <div className="af-card-grid-3">{exams.tests.map(test => <ExamCard key={test.position} test={test} />)}</div>
    {extra && extra.length > 0 && <div className="af-card-grid-3">{extra.map(test => <ExamCard key={`extra-${test.position}`} test={test} />)}</div>}
    <Surface title="Откуда требования" className="af-exam-source">
      <div className="af-info-row"><span>Дополнительные испытания</span><b>{extra === null ? unknown : extra.length ? extra.length : 'Нет'}</b></div>
      <div className="af-info-row"><span>Особые права и льготы</span><b>{unknown}</b></div>
      {exams.notes.map(note => <p className="af-caption" key={note}>{note}</p>)}
      <p className="af-caption af-catalog-source">
        <a href={exams.source.url} target="_blank" rel="noreferrer">Документ вуза от <time dateTime={exams.source.documentDate}>{day(exams.source.documentDate)}</time> ↗</a>
        {exams.source.crossCheckUrl && <>{' · '}<a href={exams.source.crossCheckUrl} target="_blank" rel="noreferrer">Сверено с таблицей на сайте ↗</a></>}
        {' · '}Проверено: <time dateTime={exams.source.checkedAt}>{day(exams.source.checkedAt)}</time>
      </p>
    </Surface>
  </>;
}

export function MissingExams() {
  return <Surface tone="soft"><h3>{unknown}</h3><p>Подтверждённые требования ЕГЭ для этой кампании ещё не добавлены.</p></Surface>;
}
