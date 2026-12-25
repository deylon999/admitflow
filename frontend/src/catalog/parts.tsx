import { publicSourceUrl } from '../shared/sourceLinks';
import { displayText, programTitle, seatText } from './display';
import { Icon } from '../components/Icons';
import { RouteLink } from '../app/RouteLink';
import { FavoriteButton } from '../features/favorites/FavoriteButton';
import { Surface } from '../shared/UI';
import type { CatalogPage, CatalogProgram, ExamRequirements, ExamTest, Provenance, University } from './types';

export const unknown = 'Нет данных';
export const formName = (value: string | null) => ({ 'full-time': 'Очная', 'part-time': 'Очно-заочная', extramural: 'Заочная', mixed: 'Смешанная' }[value ?? ''] ?? unknown);
export const fundingName = (value: string | null) => ({ budget: 'Бюджет', contract: 'Платное', paid: 'Платное', target: 'Целевое' }[value ?? ''] ?? unknown);
export { seatText } from './display';
export const universityPath = (id: string) => `/universities/${encodeURIComponent(id)}`;
export const programPath = (id: string) => `/programs/${encodeURIComponent(id)}`;

export function SourceNote({ source, compact }: { source: Provenance; compact?: boolean }) {
  const date = new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(source.verifiedAt));
  const href = publicSourceUrl(source.url);
  const label = source.kind === 'archive' ? 'Архив' : 'Источник';
  if (compact) return <p className="af-caption af-catalog-source">
    {href ? <a href={href} target="_blank" rel="noreferrer">{label} ↗</a> : <span>{source.kind === 'archive' ? 'Архив' : 'Импортированные данные'}</span>}
    {' · '}<time dateTime={source.verifiedAt} title="Дата проверки">{date}</time>
  </p>;
  return <p className="af-caption af-catalog-source">
    {href && <><a href={href} target="_blank" rel="noreferrer">Источник ↗</a>{' · '}</>}
    {source.kind === 'archive' ? 'Архив' : source.kind === 'admissions' ? 'Документ о приёме' : source.kind === 'accreditation' ? 'Реестр аккредитации Рособрнадзора' : `Мониторинг ${source.edition}`}
    {' · '}Проверено: <time dateTime={source.verifiedAt}>{date}</time>
  </p>;
}

export { ResourceState } from '../shared/ResourceState';

export const universityTitle = (university: University) => displayText(university.displayName, university.id) || displayText(university.legalName, university.id) || 'Вуз';
export function monogram(value: string, length = 2) {
  const clean = value.replace(/[^\p{L}\p{N}]+/gu, '');
  return (clean || '?').slice(0, length).toUpperCase();
}
export function branchDescription(university: University) {
  if (!university.isBranch) return 'Образовательная организация';
  const branch = university.branchInfo;
  return ['Филиал', branch?.parentUniversityName, branch?.city].filter(Boolean).join(' · ');
}

export function CatalogCard({ university, program, favorites }: { university?: University; program?: CatalogProgram; favorites?: boolean }) {
  if (program) {
    const title = programTitle(program);
    const code = displayText(program.code);
    const facts = [
      code && !title.includes(code) && code, program.year, formName(program.studyForm),
      fundingName(program.funding), seatText(program.seats),
    ].filter(value => value && value !== unknown);
    return <article className="af-program-card af-catalog-card af-result">
      <div className="af-result-content">
        <div className="af-result-context">
          <RouteLink to={universityPath(program.universityId)}>{displayText(program.universityName, program.universityId) || 'Вуз'}</RouteLink>
          {displayText(program.region) && <span>{displayText(program.region)}</span>}
        </div>
        <h3><RouteLink to={programPath(program.id)}>{title}</RouteLink></h3>
        <p>{facts.join(' · ')}{!program.studyForm && !program.funding && program.seats === null && ' · Нет данных об условиях приёма'}</p>
      </div>
      {favorites && <FavoriteButton program={program} />}
    </article>;
  }
  if (!university) return null;
  const href = universityPath(university.id);
  const name = universityTitle(university);
  const source = university.provenance;
  const period = source.kind === 'admissions' ? university.years[0] : source.edition;
  return <article className="af-program-card af-catalog-card af-university-card">
    <div className="af-initials" aria-hidden="true">{monogram(name)}</div>
    <div className="af-program-card__main">
      <div className="af-program-card__university">{displayText(university.region)}</div>
      <h3><RouteLink to={href} title={university.legalName}>{name}</RouteLink></h3>
      <p>{university.isBranch ? branchDescription(university) : university.knownProgramCount > 0 ? 'Программ: ' + university.knownProgramCount : ''}</p>
    </div>
    <div className="af-program-card__stats">
      {source.kind === 'accreditation' ? <strong>Реестр</strong> : period && <strong>{period}</strong>}
      <small>{university.accreditation ? 'Аккредитация действует' : source.kind === 'admissions' ? 'Приём' : 'Мониторинг'}</small>
    </div>
    <RouteLink to={href} className="af-open-university" aria-label="Университет ↗"><Icon name="next" size={19} /></RouteLink>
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
    <span aria-live="polite">{Math.min(offset + 1, page.total).toLocaleString('ru-RU')}–{Math.min(offset + page.items.length, page.total).toLocaleString('ru-RU')} из {page.total.toLocaleString('ru-RU')}</span>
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
