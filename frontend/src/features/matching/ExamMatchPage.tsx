import { displayText, programTitle } from '../../catalog/display';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { RouteLink } from '../../app/RouteLink';
import { program, programResults } from '../../catalog/decode';
import { formName, fundingName, programPath, seatText, universityPath } from '../../catalog/parts';
import { ApiError, request } from '../../shared/api';
import { ResourceState } from '../../shared/ResourceState';
import { EmptyMessage, Metric, PageTitle, Pill, Surface } from '../../shared/UI';
import { useResource } from '../../shared/resource';
import { matchResponse } from './decode';
import { EXAM_SUBJECTS, subjectTitle } from './subjects';
import type { MatchItem, MatchResponse, MatchStatus } from './types';

type ScoreRow = { key: number; subject: string; score: string };

const INITIAL_ROWS: ScoreRow[] = [
  { key: 1, subject: 'math', score: '' },
  { key: 2, subject: 'informatics', score: '' },
  { key: 3, subject: 'russian', score: '' },
];

const STATUS_LABEL: Record<MatchStatus, string> = {
  eligible: 'Подходит',
  ineligible: 'Не подходит',
  unknown: 'Недостаточно данных',
};

const STATUS_TONE: Record<MatchStatus, 'lime' | 'red' | 'gray'> = {
  eligible: 'lime',
  ineligible: 'red',
  unknown: 'gray',
};

const TEST_STATE_LABEL = {
  passed: 'Пройдено',
  failed: 'Не пройдено',
  unknown: 'Недостаточно данных',
} as const;

const OPTION_STATE_LABEL = {
  passed: 'зачтено',
  failed: 'ниже минимума',
} as const;

function day(value: string) {
  return new Intl.DateTimeFormat('ru-RU', { timeZone: 'UTC' }).format(new Date(value));
}

function MatchCard({ item }: { item: MatchItem }) {
  const program = item.program;
  const exams = program.examRequirements;
  return <Surface className={`af-match-card af-match-card--${item.status}`}>
    <div className="af-match-card__head">
      <div>
        <span className="af-eyebrow">{program.code ?? 'КОД НЕ УКАЗАН'} · {program.year} · {formName(program.studyForm)}</span>
        <h2><RouteLink to={programPath(program.id)}>{programTitle(program)}</RouteLink></h2>
        <p>{displayText(program.universityName) || 'Вуз'} · {displayText(program.region)} · {fundingName(program.funding)} · {seatText(program.seats)}</p>
      </div>
      <Pill tone={STATUS_TONE[item.status]}>{STATUS_LABEL[item.status]}</Pill>
    </div>
    {item.status === 'eligible'
      ? <p className="af-match-verdict">{item.reasons[0]?.message ?? 'Баллы соответствуют опубликованным требованиям.'}</p>
      : <ul className="af-match-reasons">{item.reasons.length
        ? item.reasons.map((reason, index) => <li key={`${reason.code}-${index}`}>{reason.message}</li>)
        : <li>Для этой программы не хватает подтверждённых данных.</li>}</ul>}
    {item.tests.length > 0 && <details className="af-match-tests" open>
      <summary>Как проверялись испытания</summary>
      {item.tests.map(test => <div className={`af-match-test is-${test.state}`} key={`${test.kind}-${test.position}`}>
        <div className="af-match-test__title">
          <span>{test.kind === 'additional' ? 'ДОПОЛНИТЕЛЬНОЕ' : 'ИСПЫТАНИЕ'} {test.position}</span>
          <b>{TEST_STATE_LABEL[test.state]}</b>
        </div>
        {test.options.map(option => <div className={`af-match-option is-${option.state}`} key={option.subject}>
          <span>{option.title}</span>
          <small>{option.providedScore === null ? 'балл не указан' : `${option.providedScore} из 100`} · {option.minScore === null ? 'минимум не подтверждён' : `минимум ${option.minScore}`}{option.state === 'passed' || option.state === 'failed' ? ` · ${OPTION_STATE_LABEL[option.state]}` : ''}</small>
        </div>)}
      </div>)}
    </details>}
    {!exams && <p className="af-match-note">Официальные требования ЕГЭ для этой программы и года не подтверждены. Это не означает допуск.</p>}
    <div className="af-match-card__actions">
      <RouteLink className="af-small-link" to={programPath(program.id)}>Открыть программу ↗</RouteLink>
      <RouteLink className="af-small-link" to={universityPath(program.universityId)}>Вуз ↗</RouteLink>
      {exams && <a className="af-small-link" href={exams.source.url} target="_blank" rel="noreferrer">Документ вуза ↗</a>}
    </div>
    {exams && <p className="af-caption af-catalog-source">Проверено: <time dateTime={exams.source.checkedAt}>{day(exams.source.checkedAt)}</time>{exams.source.crossCheckUrl && <>{' · '}<a href={exams.source.crossCheckUrl} target="_blank" rel="noreferrer">Сверено с вузом ↗</a></>}</p>}
  </Surface>;
}

export function ExamMatchPage() {
  const id = new URLSearchParams(window.location.search).get('program');
  return id ? <LinkedMatch key={id} id={id} /> : <ExamMatchForm />;
}

function LinkedMatch({ id }: { id: string }) {
  const linked = useResource('catalog/programs/' + encodeURIComponent(id), program);
  return <ResourceState {...linked}>{linked.data && <ExamMatchForm linkedProgram={linked.data} />}</ResourceState>;
}

function ExamMatchForm({ linkedProgram }: { linkedProgram?: ReturnType<typeof program> }) {
  const catalog = useResource('catalog/programs?limit=50', programResults);
  const [year, setYear] = useState(linkedProgram ? String(linkedProgram.year) : '');
  const [selected, setSelected] = useState(linkedProgram?.id ?? 'all');
  const [rows, setRows] = useState<ScoreRow[]>(INITIAL_ROWS);
  const [result, setResult] = useState<MatchResponse | null>(null);
  const [error, setError] = useState('');
  const [invalidScore, setInvalidScore] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const nextKey = useRef(4);
  const resultsRef = useRef<HTMLHeadingElement>(null);
  const requestVersion = useRef(0);
  const pending = useRef<AbortController | null>(null);

  const items = catalog.data?.items ?? [];
  const programs = linkedProgram && !items.some(item => item.id === linkedProgram.id) ? [...items, linkedProgram] : items;
  const years = Array.from(new Set([...(catalog.data?.years ?? []), ...(linkedProgram ? [linkedProgram.year] : [])])).sort((a, b) => b - a);
  const selectedProgram = programs?.find(program => program.id === selected && String(program.year) === year);
  const programsForYear = programs.filter(program => String(program.year) === year);
  const selectedValue = selectedProgram?.id ?? 'all';
  const usedSubjects = new Set(rows.map(row => row.subject));
  const filled = rows.filter(row => row.score.trim() !== '').length;

  const firstYear = years[0];
  useEffect(() => {
    if (!year && firstYear) setYear(String(firstYear));
  }, [year, firstYear]);
  useEffect(() => {
    if (result) resultsRef.current?.focus();
  }, [result]);
  useEffect(() => () => pending.current?.abort(), []);

  function invalidate() {
    requestVersion.current++;
    pending.current?.abort();
    setResult(null);
    setError('');
    setInvalidScore(null);
    setBusy(false);
  }

  function changeYear(value: string) {
    setYear(value);
    if (selectedProgram && String(selectedProgram.year) !== value) setSelected('all');
    invalidate();
  }

  function changeProgram(value: string) {
    setSelected(value);
    const wanted = programs.find(program => program.id === value);
    if (wanted) setYear(String(wanted.year));
    invalidate();
  }

  function changeRow(key: number, patch: Partial<ScoreRow>) {
    setRows(current => current.map(row => row.key === key ? { ...row, ...patch } : row));
    invalidate();
  }

  function addRow() {
    const unused = EXAM_SUBJECTS.find(([subject]) => !usedSubjects.has(subject));
    if (!unused) return;
    setRows(current => [...current, { key: nextKey.current++, subject: unused[0], score: '' }]);
    invalidate();
  }

  function removeRow(key: number) {
    if (rows.length === 1) return;
    setRows(current => current.filter(row => row.key !== key));
    invalidate();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError('');
    setResult(null);
    setInvalidScore(null);
    const values = rows.filter(row => row.score.trim() !== '');
    const invalid = values.find(row => !/^\d{1,3}$/.test(row.score.trim()) || Number(row.score) > 100);
    if (!values.length || invalid) {
      const { key } = invalid ?? rows[0];
      setInvalidScore(key);
      setError(invalid ? 'Баллы должны быть целыми числами от 0 до 100.' : 'Укажите хотя бы один балл.');
      (event.currentTarget.elements.namedItem(`match-score-${key}`) as HTMLInputElement | null)?.focus();
      return;
    }
    const exams = values.map(row => ({ subject: row.subject, score: Number(row.score) }));
    if (new Set(exams.map(exam => exam.subject)).size !== exams.length) {
      setError('Предметы не должны повторяться.');
      return;
    }
    const programIds = selectedProgram ? [selectedProgram.id] : programsForYear.slice(0, 50).map(program => program.id);
    if (!programIds.length) {
      setError('Для выбранной кампании нет подтверждённых программ.');
      return;
    }
    const version = ++requestVersion.current;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    try {
      const data = await request('catalog/match', matchResponse, {
        method: 'POST',
        signal: controller.signal,
        json: { year: Number(year), programIds, exams },
      });
      if (controller.signal.aborted || version !== requestVersion.current) return;
      setResult(data);
    } catch (failure) {
      if (controller.signal.aborted || version !== requestVersion.current) return;
      setError(failure instanceof ApiError ? failure.message : 'Не удалось проверить данные.');
    } finally {
      if (!controller.signal.aborted && version === requestVersion.current) setBusy(false);
    }
  }

  const eligible = result?.items.filter(item => item.status === 'eligible').length ?? 0;
  const ineligible = result?.items.filter(item => item.status === 'ineligible').length ?? 0;
  const uncertain = result?.items.filter(item => item.status === 'unknown').length ?? 0;

  return <section className="af-match-page">
    <PageTitle kicker="ПОДБОР ПО ЕГЭ" title="Какие направления подходят по твоим баллам?"
      description="Проверяем опубликованные требования выбранной кампании. Это не прогноз и не гарантия зачисления."
      action={<RouteLink className="af-action af-action--outline" to="/programs">Каталог направлений ↗</RouteLink>} />
    <ResourceState {...catalog}>
      {catalog.data && (programs?.length === 0
        ? <EmptyMessage title="Нет подтверждённых программ" description="Откройте каталог, чтобы проверить доступность опубликованных программ."
          action={<RouteLink className="af-action af-action--primary" to="/programs">Открыть каталог ↗</RouteLink>} />
        : <>
          <div className="af-split-grid af-split-grid--form">
            <Surface title="Твои баллы" description="Укажи предметы и баллы. Незаполненный предмет остаётся неизвестным.">
              <form className="af-match-form" onSubmit={submit} noValidate aria-busy={busy}>
                <div className="af-form-grid">
                  <div className="af-match-program">
                    <label className="af-field">
                      <span>ПРОГРАММА</span>
                      <select value={selectedValue} onChange={event => changeProgram(event.target.value)}>
                        <option value="all">Вся выборка ({Math.min(programsForYear.length, 50)})</option>
                        {programsForYear.map(program => <option key={program.id} value={program.id}>{displayText(program.universityName) || 'Вуз'} — {programTitle(program)}</option>)}
                      </select>
                    </label>
                    {selectedProgram && <p className="af-caption af-match-program__name" aria-hidden="true">
                      {selectedProgram.universityName} — {programTitle(selectedProgram)}
                    </p>}
                  </div>
                  <label className="af-field">
                    <span>ГОД ПОСТУПЛЕНИЯ</span>
                    <select value={year} onChange={event => changeYear(event.target.value)}>
                      {years.map(value => <option key={value} value={String(value)}>{value}</option>)}
                    </select>
                  </label>
                  <div className="af-form-grid__label">БАЛЛЫ ЕГЭ</div>
                  {rows.map((row, index) => <div className="af-score-row" key={row.key}>
                    <label className="af-field">
                      <span>ПРЕДМЕТ</span>
                      <select aria-label={`Предмет ${index + 1}`} value={row.subject}
                        onChange={event => changeRow(row.key, { subject: event.target.value })}>
                        {EXAM_SUBJECTS.map(([subject, title]) => <option key={subject} value={subject}
                          disabled={subject !== row.subject && usedSubjects.has(subject)}>{title}</option>)}
                      </select>
                    </label>
                    <label className="af-field">
                      <span>БАЛЛ</span>
                      <input aria-label={`Балл: ${subjectTitle(row.subject)}`} type="text" inputMode="numeric"
                        name={`match-score-${row.key}`} aria-invalid={invalidScore === row.key || undefined}
                        aria-describedby={invalidScore === row.key ? 'match-score-error' : undefined}
                        autoComplete="off" maxLength={3} placeholder="—" value={row.score}
                        onChange={event => changeRow(row.key, { score: event.target.value })} />
                    </label>
                    <button type="button" className="af-score-remove" aria-label={`Удалить ${subjectTitle(row.subject)}`}
                      disabled={rows.length === 1} onClick={() => removeRow(row.key)}>×</button>
                    {invalidScore === row.key && <p className="af-form-error af-field--full" id="match-score-error" role="alert">{error}</p>}
                  </div>)}
                </div>
                {catalog.data.nextOffset !== null && <p className="af-caption">Нужной программы нет в выборке? Откройте её карточку в каталоге и перейдите к проверке баллов.</p>}
                <button type="button" className="af-action af-action--outline af-add-score" disabled={rows.length >= EXAM_SUBJECTS.length}
                  onClick={addRow}>+ Добавить предмет</button>
                <div className="af-form-footer">
                  <span>Указано: <b>{filled}</b> из {rows.length}</span>
                  <button className="af-action af-action--primary" type="submit" disabled={busy}>{busy ? 'Проверяем…' : 'Проверить допуск'}</button>
                </div>
              </form>
              {error && invalidScore === null && <p className="af-form-error" role="alert">{error}</p>}
            </Surface>
            <Surface tone="blue" className="af-match-side">
              <Pill tone="lime">ТРИ ЧЕСТНЫХ СОСТОЯНИЯ</Pill>
              <h2>Что показывает проверка</h2>
              <div className="af-match-side__state"><b>Подходит</b><span>Все опубликованные минимумы выполнены.</span></div>
              <div className="af-match-side__state"><b>Не подходит</b><span>Есть подтверждённое испытание ниже минимума.</span></div>
              <div className="af-match-side__state"><b>Недостаточно данных</b><span>Нет балла, минимум не подтверждён или правила не собраны.</span></div>
              <p className="af-caption">Отсутствие правил не означает допуск. Процент поступления не рассчитывается.</p>
            </Surface>
          </div>
          {result && <div className="af-match-results">
            <div className="af-section-heading"><h2 tabIndex={-1} ref={resultsRef}>Персональная проверка</h2><Pill tone="blue">{result.total} программ</Pill></div>
            <div className="af-grid-metrics af-match-summary">
              <Metric label="ПОДХОДИТ" value={eligible} tone="lime" />
              <Metric label="НЕ ПОДХОДИТ" value={ineligible} />
              <Metric label="НЕДОСТАТОЧНО ДАННЫХ" value={uncertain} tone="blue" />
            </div>
            <div className="af-match-list">{result.items.map(item => <MatchCard item={item} key={item.program.id} />)}</div>
            <Surface tone="soft" title="Границы проверки" description={result.disclaimer}>
              <ul className="af-match-assumptions">{result.assumptions.map(assumption => <li key={assumption}>{assumption}</li>)}</ul>
            </Surface>
          </div>}
        </>)}
    </ResourceState>
  </section>;
}
