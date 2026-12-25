import { publicSourceUrl } from '../../shared/sourceLinks';
import { compactTitle, displayText } from '../../catalog/display';
import { formName, universityPath, fundingName, unknown as missing } from '../../catalog/parts';
import { SubscriptionAction } from '../notifications/NotificationSettings';
import { ResourceState } from '../../shared/ResourceState';
import { Action, EmptyMessage, Metric, PageTitle, Pill, Surface } from '../../shared/UI';
import { consentName, day, participationName, unknown } from './format';
import { useCompetitionRows } from './resources';
import { RouteLink } from '../../app/RouteLink';
import { Icon } from '../../components/Icons';
import { ScoreCheck } from './ScoreCheck';
import { Warnings } from './Warnings';

const FILTERS = [['', 'Все'], ['yes', 'Согласие есть'], ['no', 'Без согласия'], ['unknown', 'Согласие неизвестно']] as const;

export function CompetitionPage({ id }: { id: string }) {
  const { info, summary, participation, consent, priority, offset, rankFrom, update, rows } = useCompetitionRows(id);
  const data = info.data;
  const sourceUrl = publicSourceUrl(data?.snapshot.sourceUrl);
  const stats = summary.data;
  const consistent = stats && data && stats.snapshotId === data.snapshot.id && stats.total === data.snapshot.rowCount;
  const [title, ...profile] = compactTitle(displayText(data?.title, id)).split(' — ');
  const level = data && ({ bachelor: 'Бакалавриат', specialist: 'Специалитет', master: 'Магистратура' } as Record<string, string>)[data.level];
  const reload = () => { info.retry(); rows.retry(); summary.retry(); };
  return <ResourceState {...info} hasData={!!data}>
    {data && <div className="af-contest">
      <nav className="af-contest-path" aria-label="Навигация по конкурсу">
        <RouteLink to="/app/competitions">Конкурсные списки</RouteLink>
        <Icon name="next" size={14} />
        <RouteLink to={universityPath(data.universityId)}>{displayText(data.universityName, data.universityId) || 'Вуз'}</RouteLink>
        <Pill tone={data.snapshot.kind === 'archive' ? 'gray' : 'blue'}>{data.snapshot.kind === 'archive' ? 'Архив' : 'Приём'} {data.year}</Pill>
      </nav>
      <PageTitle title={title || 'Конкурсная группа'} description={profile.join(' — ')} />
      <div className="af-contest-meta">
        <span>{[level, formName(data.studyForm), fundingName(data.funding)].filter(v => v && v !== missing).join(' · ')}</span>
        <span>Снимок от <time dateTime={data.snapshot.fetchedAt}>{day(data.snapshot.fetchedAt)}</time></span>
        {sourceUrl && <a href={sourceUrl} target="_blank" rel="noreferrer">Источник ↗</a>}
        <button type="button" className="af-action af-action--outline" onClick={reload}
          disabled={info.loading || rows.loading || summary.loading} title="Загрузить последний доступный снимок">
          <Icon name="refresh" size={16} />Обновить
        </button>
      </div>
      <SubscriptionAction objectType="competition_group" objectId={id} />
      <div className="af-grid-metrics">
        {data.myRank !== null && <Metric label="Ваша позиция" value={data.myRank} hint="в списке вуза" tone="lime" />}
        <Metric label="Мест" value={data.snapshot.seats ?? unknown} hint="в конкурсе" />
        <Metric label="Заявлений" value={data.snapshot.rowCount} hint={data.snapshot.complete ? 'полный список' : 'неполный список'} />
        {consistent && <>
          {data.consentPublished && <Metric label="С согласием" value={stats.byConsent.yes}
            hint={stats.activeConsent !== null && !stats.byParticipation.unknown ? 'Из них участвуют: ' + stats.activeConsent : 'по всему списку'} />}
          {stats.byParticipation.unknown < stats.total && <Metric label="Зачислено" value={stats.byParticipation.enrolled}
            hint={stats.byParticipation.unknown ? 'по известным статусам' : 'по данным списка'} />}
          {stats.enrolledMinimum !== null && data.snapshot.complete &&
            <Metric label="Минимум баллов" value={stats.enrolledMinimum} hint="среди зачисленных" tone="lime" />}
        </>}
      </div>
      {consistent && <ScoreCheck key={data.snapshot.id} summary={stats} />}
      {(summary.error || (stats && !consistent && !summary.loading && !info.loading)) &&
        <p className="af-caption">Не удалось сверить статистику со снимком. Обновите список.</p>}
      <Warnings codes={data.warnings} />
      <div className="af-contest-tools">
        <Action to={'/app/competitions/' + encodeURIComponent(id) + '/competitors'} variant="outline">Анализ конкуренции ↗</Action>
        <Action to="/app/watchlist" variant="outline">Мои направления</Action>
      </div>
      <Surface title="Участники конкурса">
        <div className="af-table-toolbar">
          <div className="af-tabs">{FILTERS.map(([value, label]) => <button type="button" key={value} aria-pressed={consent === value} className={consent === value ? 'is-active' : ''} onClick={() => update('consent', value)}>{label}</button>)}</div>
          <div className="af-competition-controls">
            <select aria-label="Участие" value={participation} onChange={e => update('participation', e.target.value)}>
              <option value="">Все статусы</option>
              <option value="active">Участвуют</option>
              <option value="enrolled">Зачислены</option>
              <option value="withdrawn">Отозвали заявление</option>
              <option value="unknown">Статус неизвестен</option>
            </select>
            {data.prioritiesPublished && <select aria-label="Приоритет" value={priority} onChange={e => update('priority', e.target.value)}>
              <option value="">Любой приоритет</option><option value="first">Только приоритет 1</option><option value="known">Приоритет указан</option><option value="unknown">Приоритет не указан</option>
            </select>}
            <input inputMode="numeric" aria-label="Перейти к месту" placeholder="Перейти к месту" value={rankFrom} onChange={e => update('rankFrom', e.target.value.replace(/\D/g, '').slice(0, 6))} />
          </div>
        </div>
        <ResourceState {...rows} hasData={!!rows.data}>
          {rows.data && (rows.data.items.length ? <>
            <div className="af-table-scroll" tabIndex={0} role="region" aria-label="Таблица конкурсного списка"><table className="af-table af-competition-table"><thead><tr><th>№</th><th>Баллы</th><th>Согласие</th>{data.prioritiesPublished && <th>Приоритет</th>}<th>Участие</th></tr></thead>
              <tbody>{rows.data.items.map(row => <tr key={row.officialRank} className={row.mine ? 'is-me' : row.participation === 'enrolled' ? 'is-enrolled' : ''}>
                <td>{row.officialRank}{row.mine && <Pill tone="lime">Вы</Pill>}</td><td>{row.score ?? '—'}</td><td><span className={row.consent ? 'af-consent-yes' : undefined}>{row.consent === null ? '—' : consentName(row.consent)}</span></td>
                {data.prioritiesPublished && <td>{row.priority ?? '—'}</td>}<td>{row.participation === 'unknown' ? '—' : participationName[row.participation]}</td>
              </tr>)}</tbody></table></div>
            <nav className="af-catalog-pagination" aria-label="Страницы списка">
              <button type="button" className="af-action af-action--outline" disabled={offset === 0 || rows.loading} onClick={() => update('offset', String(Math.max(0, offset - 50)))}>Назад</button>
              <span aria-live="polite">{offset + 1}–{offset + rows.data.items.length} из {rows.data.total}</span>
              <button type="button" className="af-action af-action--outline" disabled={rows.data.nextOffset === null || rows.loading} onClick={() => update('offset', String(rows.data!.nextOffset!))}>Далее</button>
            </nav>
          </> : <EmptyMessage title="Нет строк" description="Под выбранные условия в этом снимке строк нет." />)}
        </ResourceState>
        <p className="af-caption">Строки идут в порядке вуза. Прочерк означает, что сведения не опубликованы. Коды поступающих скрыты.</p>
      </Surface>
      <Surface title="Источник и обновления">
        {sourceUrl && <p><a href={sourceUrl} target="_blank" rel="noreferrer">Официальный список ↗</a></p>}
        <p>Снимок получен <time dateTime={data.snapshot.fetchedAt}>{day(data.snapshot.fetchedAt)}</time>{data.snapshot.sourceUpdatedAt && <>, источник обновлён <time dateTime={data.snapshot.sourceUpdatedAt}>{day(data.snapshot.sourceUpdatedAt)}</time></>}.</p>
        {data.history.map((snapshot, index) => {
          const previous = data.history[index + 1];
          const comparable = previous && Date.parse(snapshot.fetchedAt) > Date.parse(previous.fetchedAt);
          const rowChange = comparable ? snapshot.rowCount - previous.rowCount : null;
          const seatChange = comparable && snapshot.seats !== null && previous.seats !== null
            ? snapshot.seats - previous.seats : null;
          const signed = (change: number) => change > 0 ? `+${change}` : String(change);
          return <div key={snapshot.id}>
            <div className="af-info-row">
              <span>Получен <time dateTime={snapshot.fetchedAt}>{day(snapshot.fetchedAt)}</time>{snapshot.sourceUpdatedAt && <> · источник обновлён <time dateTime={snapshot.sourceUpdatedAt}>{day(snapshot.sourceUpdatedAt)}</time></>}{snapshot.published ? ' · показан' : ''}</span>
              <b>{snapshot.rowCount} строк · мест {snapshot.seats ?? unknown}</b>
            </div>
            {comparable && rowChange !== null && <p className="af-caption">
              К снимку от <time dateTime={previous.fetchedAt}>{day(previous.fetchedAt)}</time>
              {' · строк '}{signed(rowChange)}{seatChange !== null && ` · мест ${signed(seatChange)}`}
            </p>}
          </div>;
        })}
      </Surface>
    </div>}
  </ResourceState>;
}
