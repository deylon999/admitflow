import { useState } from 'react';
import type { CompetitionSummary } from './decode';
import { Surface } from '../../shared/UI';

type Scores = NonNullable<CompetitionSummary['distribution']>;

export function position(scores: Scores, value: number) {
  let first = 1;
  for (const row of scores) {
    if (row.score < value) break;
    if (row.score === value) return { first, last: first + row.count };
    first += row.count;
  }
  return { first, last: first };
}

function boundary(scores: Scores, seats: number | null, field: 'count' | 'consent') {
  if (!seats) return null;
  let left = seats;
  for (const row of scores) {
    left -= row[field];
    if (left <= 0) return row.score;
  }
  return null;
}

export function ScoreCheck({ summary }: { summary: CompetitionSummary }) {
  const [value, setValue] = useState('');
  const [submitted, setSubmitted] = useState<number | null>(null);
  const scores = summary.distribution;
  if (!scores?.length) return null;
  const result = submitted === null ? null : position(scores, submitted);
  const full = summary.scoreKnown === summary.total;
  const overall = full ? boundary(scores, summary.seats, 'count') : null;
  const consent = full && !summary.byConsent.unknown ? boundary(scores, summary.seats, 'consent') : null;
  return <Surface className="af-score-check">
    <div>
      <h2>Какое место заняли бы ваши баллы?</h2>
      <p>Сравнение по сумме баллов с {summary.scoreKnown} заявками. Приоритеты и особые права не учитываются.</p>
      <form onSubmit={event => {
        event.preventDefault();
        setSubmitted(Number(value.replace(',', '.')));
      }}>
        <label className="af-field">
          <input required inputMode="decimal" pattern="[0-9]{1,4}([.,][0-9]{1,4})?" maxLength={9}
            placeholder="Сумма баллов" aria-label="Сумма баллов" title="Введите сумму баллов, например 270 или 270,5"
            value={value} onChange={event => { setValue(event.target.value); setSubmitted(null); }} />
        </label>
        <button type="submit" className="af-action af-action--primary">Показать место</button>
      </form>
      {result && <div role="status" className="af-score-result">
        <strong>По баллам: {result.first}{result.last !== result.first && '–' + result.last} место</strong>
        <p>Выше по баллам: {result.first - 1}. С такой же суммой: {result.last - result.first}.
          {!full && ' Не все баллы опубликованы.'} Это ориентир, зачисление определяет вуз.</p>
      </div>}
    </div>
    {overall !== null && <div className="af-boundary">
      <h3>Граница по баллам</h3>
      <div>Все заявления <b>{overall}</b></div>
      {consent !== null && <div>С согласием <b>{consent}</b></div>}
      <p>Балл на позиции № {summary.seats} при сортировке по сумме. Официальный порядок может отличаться.</p>
    </div>}
  </Surface>;
}
