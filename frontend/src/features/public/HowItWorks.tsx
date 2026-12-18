import { Action, PageTitle, Surface } from '../../shared/UI';

export function HowItWorks() {
  return (
    <>
      <PageTitle kicker="МЕТОДИКА" title="Как проверяем требования ЕГЭ" description="Проверка опирается на опубликованные правила программы и выбранной кампании." />
      <div className="af-method-grid">
        {[['01', 'Выберите кампанию', 'У каждой программы свои предметы, минимумы и дополнительные испытания.', 'blue'], ['02', 'Укажите баллы', 'Сервис сравнит их с подтверждёнными требованиями.', 'lime'], ['03', 'Проверьте источник', 'На карточке можно открыть документ вуза и узнать дату проверки.', 'orange'], ['04', 'Оцените полноту данных', 'Если условия или баллы неизвестны, допуск остаётся неизвестным.', 'violet']].map(([num, title, desc, tone]) => (
          <Surface key={num} tone={tone as 'blue' | 'lime' | 'orange' | 'violet'}>
            <div className="af-method-number">{num}</div>
            <h2>{title}</h2><p>{desc}</p>
          </Surface>
        ))}
      </div>
      <Surface title="Прогноз поступления пока недоступен" description="Проверка требований показывает допуск к конкурсу. Решение о зачислении принимает приёмная комиссия."><Action to="/app/forecast">Проверить требования ↗</Action> <Action to="/app/forecast?mode=demo" variant="outline">Демо прогноза ↗</Action></Surface>
    </>
  );
}
