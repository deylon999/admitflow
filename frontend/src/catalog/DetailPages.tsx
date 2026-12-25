import { publicSourceUrl } from '../shared/sourceLinks';
import { displayText, programTitle, compactTitle } from './display';
import { SubscriptionAction } from '../features/notifications/NotificationSettings';
import { FavoriteButton, FavoriteFeedback } from '../features/favorites/FavoriteButton';
import { Action, EmptyMessage, PageTitle, Pill, Surface } from '../shared/UI';
import { RouteLink } from '../app/RouteLink';
import { YearField } from './fields';
import { AccreditationNote, branchDescription, CatalogCard, ExamRequirementsView, formName, fundingName, MissingExams, monogram, Pagination, ResourceState, seatText, SourceNote, universityPath, universityTitle, unknown } from './parts';
import { useCatalog, useCatalogFilters } from './state';
import { program, programResults, university as decodeUniversity } from './decode';

export function UniversityPage({ id }: { id: string }) {
  const university = useCatalog(`universities/${encodeURIComponent(id)}`, decodeUniversity);
  const { params, update } = useCatalogFilters();
  const year = params.get('year') ?? '';
  const offset = Number(params.get('offset') ?? 0);
  const query = new URLSearchParams({ universityId: id, offset: String(offset) });
  if (year) query.set('year', year);
  const officialUrl = publicSourceUrl(university.data?.officialUrl);
  const nameSource = university.data?.displayNameSource;
  const nameSourceUrl = publicSourceUrl(nameSource?.url);
  const courses = useCatalog(`programs?${query}`, programResults);
  return <div className="af-catalog-detail">
    <ResourceState {...university}>
      {university.data && <>
        <div className={`af-profile-hero ${universityTitle(university.data).length > 16 ? 'af-profile-hero--long-name' : ''}`}>
          <div><span>{university.data.isBranch ? 'ФИЛИАЛ' : 'УНИВЕРСИТЕТ'}{displayText(university.data.region) && ' · ' + displayText(university.data.region)}</span><h1>{universityTitle(university.data)}</h1>{university.data.legalName !== universityTitle(university.data) && <p>{university.data.legalName}</p>}
            {university.data.isBranch && <p>{branchDescription(university.data)}</p>}
            {university.data.knownProgramCount > 0 && <Action to={`/programs?universityId=${encodeURIComponent(id)}`} variant="lime">Программы университета ↗</Action>}
          </div>
          <div className="af-profile-hero__circle">{monogram(universityTitle(university.data), 1)}</div>
        </div>
        <div className="af-grid-metrics">
          <Surface tone="lime"><strong className="af-big-number">{university.data.knownProgramCount}</strong><p>Подтверждено программ</p></Surface>
          {university.data.years.length > 0 && <Surface><strong className="af-big-number">{university.data.years.join(', ')}</strong><p>Приёмная кампания</p></Surface>}
        </div>
        <SourceNote source={university.data.provenance} />
        {nameSource && nameSourceUrl && <p className="af-caption af-catalog-source af-university-name-source">
          <a href={nameSourceUrl} target="_blank" rel="noreferrer">{({ official: 'Официальное краткое наименование', normalized: 'Название без юридической формы', manual: 'Проверенное название', original: 'Исходное наименование' })[nameSource.kind]} ↗</a>
          {' · '}Проверено: <time dateTime={nameSource.verifiedAt}>{new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(nameSource.verifiedAt))}</time>
        </p>}
        {university.data.branchInfo && <p className="af-caption af-catalog-source"><a href={university.data.branchInfo.url} target="_blank" rel="noreferrer">Сведения о филиале ↗</a>{' · '}Проверено: <time dateTime={university.data.branchInfo.verifiedAt}>{new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(university.data.branchInfo.verifiedAt))}</time></p>}
        <AccreditationNote university={university.data} />
        {officialUrl && <a className="af-small-link" href={officialUrl} target="_blank" rel="noreferrer">Официальный сайт ↗</a>}
        <div className="af-section-heading"><h2>Программы университета</h2><Pill tone="blue">{courses.data ? `Программ: ${courses.data.total.toLocaleString('ru-RU')}` : '…'}</Pill></div>
        {(year || university.data.years.length > 1) && <div className="af-search-panel"><YearField value={year} years={university.data.years} onChange={value => update('year', value)} /></div>}
        <ResourceState {...courses}>
          {courses.data && <>
            {courses.data.items.length ? <div className="af-program-grid">{courses.data.items.map(program => <CatalogCard key={program.id} program={program} />)}</div>
              : <EmptyMessage title="Нет данных" description="Подтверждённые программы выбранной кампании ещё не добавлены." />}
            <Pagination page={courses.data} offset={offset} onOffset={value => update('offset', String(value))} />
          </>}
        </ResourceState>
      </>}
    </ResourceState>
  </div>;
}

export function ProgramDetail({ id }: { id: string }) {
  const resource = useCatalog(`programs/${encodeURIComponent(id)}`, program);
  const item = resource.data;
  const form = formName(item?.studyForm ?? null);
  const archive = item?.provenance.kind === 'archive';
  return <div className="af-catalog-detail">
    <ResourceState {...resource}>
      {item && <>
        <PageTitle kicker={[displayText(item.universityName, item.universityId), displayText(item.region)].filter(Boolean).join(' · ')}
          title={programTitle(item)} description={item.code && !programTitle(item).includes(item.code) ? displayText(item.code) : undefined}
          action={<><FavoriteButton program={item} /><SubscriptionAction objectType="program" objectId={item.id} /><Action to={universityPath(item.universityId)}>Университет ↗</Action></>} />
        {!archive && <FavoriteFeedback />}
        <Surface title="Параметры приёма">
          <p className="af-caption">Нет данных об историческом проходном балле. Прогноз для этой кампании пока недоступен.</p>
          <div className="af-info-row"><span>{item.funding === 'budget' ? 'Бюджетных мест' : fundingName(item.funding) === 'Платное' ? 'Мест по договору' : 'Мест'}</span><b>{item.seats ?? unknown}</b></div>
          <div className="af-info-row"><span>Форма обучения</span><b>{form}</b></div>
          {item.category === 'general' && <div className="af-info-row"><span>Конкурс</span><b>Общий</b></div>}
          <div className="af-info-row"><span>Приёмная кампания</span><b>{item.year}{archive ? ' · Архив' : ''}</b></div>
          {!archive && item.competitionGroups.map(group => <div className="af-info-row" key={group.id}>
            <span>{compactTitle(displayText(group.title, group.id)) || 'Конкурсная группа'}<br/><RouteLink className="af-small-link"
              to={`/app/history?group=${encodeURIComponent(group.id)}`}>История моей позиции ↗</RouteLink></span><b>{formName(group.studyForm)} · {fundingName(group.funding)} · {seatText(group.seats)}</b>
          </div>)}
        </Surface>
        <div className="af-section-heading"><h2>Какие экзамены учитывать</h2><Action to={`/app/forecast?program=${encodeURIComponent(item.id)}`} variant="outline">Проверить мои баллы ↗</Action></div>
        {item.examRequirements ? <ExamRequirementsView exams={item.examRequirements} /> : <div className="af-card-grid-3"><MissingExams /></div>}
        <Surface title="Источник данных">
          <SourceNote source={item.provenance} />
          {archive && <p>Количество мест относится к указанному конкурсу и архивной кампании {item.year} года.</p>}
          <RouteLink className="af-small-link" to={universityPath(item.universityId)}>Все программы университета ↗</RouteLink>
        </Surface>
      </>}
    </ResourceState>
  </div>;
}
