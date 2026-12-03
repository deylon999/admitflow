# KAN-227 — аудит source pipeline и базовый реестр источников

Дата: 2026-12-03. База: `main` `6f27f6c`. PR 1 содержит только аудит и
воспроизводимый baseline. PR 2 добавляет национальный inventory-инструмент.
В этих PR нет новых парсеров, регистрации источников, изменений API и миграций.

## Метод

Прочитаны фактические модели, registry, fetcher, worker, validation, publishing,
status, coverage, API и тесты. Числа ниже получены из committed-артефактов
скриптом:

```bash
backend/.venv/Scripts/python.exe scripts/qa/audit_kan227.py \
  --output test-results/kan227-baseline.json
```

Скрипт не ходит в сеть, не читает БД и ничего не записывает в PostgreSQL.

## Что уже есть

| Слой | Фактическое состояние |
|---|---|
| Модели | `Source`, `SourceSnapshot`, `CandidateEntry`, `PublishedSnapshot`, `SourceOperation`, `SourceJob` |
| Реестр | Закрытый `Registry`; адаптер без `Attestation` не публикует данные |
| Production default | `PRODUCTION_REGISTRY` пуст; runtime-адаптеры появляются только при `SOURCE_IDENTITY_KEY` |
| Получение | Отдельный fetch-процесс, HTTPS/домены/TLS/redirect/размер/таймаут, без наследования `DATABASE_URL` |
| Worker | Очередь, lease, fencing token, retry/backoff, heartbeat, bounded fetch, quarantine |
| Проверка | `validate_list`: identity, schema, complete, row count, дубли, официальный порядок, регрессия строк/мест |
| Публикация | Одна транзакция: immutable `SourceSnapshot` + `CandidateEntry` + `PublishedSnapshot`; предыдущий snapshot сохраняется |
| Raw | Content-addressed `RawStore`, отдельный от публичных API |
| Статус | `disabled/unknown/archive/fresh/stale/source_error/quarantined/unsupported` |
| Покрытие | `national_coverage` по слоям: каталог, программы, требования ЕГЭ, конкурсные списки; target=0.6 |
| API | `/groups`, `/competitions/{id}`, `/rows`, `/summary`, source status, coverage |
| Frontend | KAN-228 читает реальные опубликованные snapshots; candidate keys и row refs не выдаются |

## Baseline по committed-профилям

| Показатель | Значение |
|---|---:|
| Знаменатель реестра аккредитации | 785 головных организаций |
| Организаций в реестре | 790 |
| Только в реестре, без каталога | 109 |
| Записей каталога | 1257 (edition 2025) |
| Reviewed profiles | 15 |
| Из них HTML-table | 15 |
| Из них JSON/CSV | 0 |
| Аттестованных профилей | 15 |
| Университетов с reviewed-списками | 5 |
| Головных организаций с reviewed-списками | 4 |
| Доля головных организаций | **0.51% (4/785)** |
| Год профилей | только 2026 |
| Тип профилей | все 15 — `archive` |
| Live-профили 2027 | 0 |

Профили:

| Source | Вуз | Домен | Adapter |
|---|---|---|---|
| `bgu-2026-080301-contract` | БГУ — Байкальский государственный университет | bgu.ru | filtered-table-v1 |
| `guap-2026-math-contract` | ГУАП | priem.guap.ru | html-table-v1 |
| `sgu-2026-4576` | СГУ им. Н. Г. Чернышевского | www.sgu.ru | html-table-v2 |
| `sgu-2026-4588` | СГУ им. Н. Г. Чернышевского | www.sgu.ru | html-table-v1 |
| 7 × `section-110420-*` | Уральский институт фондового рынка | uifr.ru | section-table-v1 |
| 4 × `section-1881-*` | МИЭПП | www.miepl.ru | section-table-v1 |

Это доказывает работу pipeline на нескольких семействах HTML-таблиц, но **не
является национальным покрытием**.

## Что уже пригодно для масштабирования

- Адаптер описывается профилем, а не отдельным кодом под каждый вуз.
- Есть четыре проверенных HTML-семейства: обычная таблица, schema-set,
  секции, filtered table.
- JSON/CSV decoder уже реализован, но не имеет ни одного аттестованного профиля.
- Batch registration ограничена 100 профилями за операцию; profile catalog
  рассчитан на 20 000 профилей.
- Worker и публикация уже выдерживают повторную обработку, конкурентные
  обновления и сохранение предыдущего snapshot.
- API и frontend уже умеют читать опубликованный snapshot без переписывания.

## Подтверждённые пробелы

1. **Нет полного реестра 785 головных вузов с состоянием источника.** Есть
   `scripts/data/source_inventory.py`, но он обходит домашние страницы каталога
   и не формирует реестр именно конкурсных списков по головному знаменателю.
2. **Нет ни одного аттестованного JSON/CSV профиля.** Decoder есть, production
   evidence отсутствует.
3. **Нет XLSX/PDF.** Если источники используют эти форматы, нужен отдельный
   scoped adapter, а не обещание «поддержим всё».
4. **Нет live-профилей 2027.** Все reviewed-профили — архив 2026. Кампания 2027
   на дату аудита не подтверждена как опубликованная.
5. **Покрытие 0.51%, а не 60%.** `national_coverage` уже считает правильные слои,
   но фактических опубликованных списков мало.
6. **Нет процесса массового onboarding.** Нужны: реестр источников, причина
   отказа, владелец, дата проверки, версия адаптера, независимая сверка.
7. **Production registry пуст без operator key.** Это правильно для безопасности,
   но массовый сбор требует явного operator-runbook и allowlist.
8. **Формат 100% vs 60% не согласован.** В T320/KAN-218 зафиксировано `>=60%`
   (471/785), а KAN-227 требует 100% как условие завершения. Это противоречие
   нужно решить до старта массового сбора.
9. **Production scheduling не проверен.** Локальный worker/retry тестируется,
   но реальное регулярное обновление требует staging/TLS/HTTPS и мониторинга.
   На Windows worker-модуль не импортируется из-за POSIX `resource`; полная
   проверка worker выполняется в Linux CI.
10. **PDF/XLSX и динамический JS не поддержаны.** CAPTCHA/авторизация/обход
    защиты запрещены.

## Решение по объёму

Рекомендую не делать «100% любой ценой». Принять следующую шкалу:

| Этап | Критерий |
|---|---|
| PR 1 | Аудит, baseline, реестр 785 головных вузов без сети |
| PR 2 | 3 семейства × 3–5 реальных источников, независимая сверка |
| PR 3 | Автоматическое обновление, retry/lease/quarantine, сохранение snapshot |
| PR 4 | API/coverage, отчёт по всем 785, причины отказов |
| PR 5+ | Масштабирование до согласованного покрытия; 60% — gate, 100% — ориентир |

Форматы:

- HTML-table — уже есть;
- CSV/JSON — следующий приоритет при наличии реальных источников;
- XLSX/PDF — отдельные задачи под конкретный источник с fixture и независимой
  сверкой;
- динамический JS, CAPTCHA, авторизация и обход ограничений — не входят.

## Инструмент национального inventory

В PR 2 добавлен `scripts/data/kan227_national_inventory.py`:

```bash
backend/.venv/Scripts/python.exe scripts/data/kan227_national_inventory.py \
  --workers 6 \
  --cache backend/var/research/kan227-homepages \
  --output test-results/kan227-national-inventory.json
```

Он делает ровно один homepage-обход на каждую головную организацию:

- официальный URL из реестра или каталога;
- robots и bounded fetch;
- admissions-ссылки и их score;
- форматные подсказки;
- текущие reviewed-профили;
- причина `unknown_site`/`invalid_site`/`unavailable`;
- без скачивания конкурсных списков и без регистрации источников.

Полный прогон по 785 головам является observation registry, а не заявлением
о покрытии. Для следующего этапа есть read-only ранжирование:

```bash
backend/.venv/Scripts/python.exe scripts/qa/kan227_pilot_candidates.py \
  --input test-results/kan227-national-inventory.json \
  --output test-results/kan227-pilot-candidates.json
```

Ранжирование — эвристика для ручного выбора пилота: reviewed-профиль, ссылка
на список, admissions-ссылка, форматные подсказки и состояние сайта. Оно не
является attestation и не разрешает публикацию.

## Пилот

Для PR 2 предлагаю 3 семейства:

1. `reviewed-section-table-v1` — несколько секций одного источника.
2. `reviewed-html-table-v1/v2` — обычная и schema-set таблица.
3. `reviewed-csv-list-v1` или `reviewed-json-list-v1` — только если найден
   реальный официальный источник.

Пилотные критерии:

- стабильная группа KAN-218;
- официальный URL;
- fixture без персональных данных;
- независимая сверка всех строк;
- один snapshot;
- повторная загрузка без дублей;
- сохранение предыдущего snapshot;
- отсутствие candidate keys в API.

## Следующие шаги

1. Согласовать 60% gate vs 100% ориентир.
2. Добавить в PR 2 inventory-скрипт по 785 головным организациям.
3. Выбрать 3–5 источников с доступными официальными списками.
4. Реализовать один новый source family, а не парсер под каждый вуз.
5. Провести независимую сверку оригинала.
6. Только после этого включать worker и coverage-отчёт.

## Ограничения этого PR

- Сеть не сканировалась.
- Реальные сайты вузов не проверялись.
- PostgreSQL не читался.
- Не утверждается, что 785 вузов доступны или разрешены к сбору.
- Не утверждается, что 15 профилей — актуальные списки 2027 года.
