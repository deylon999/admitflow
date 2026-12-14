# Backend integration, 14 декабря 2026

База каталога — `feat/kan-218-acceptance` на `38649c6dd643b8b9219cc5aa07a4790c0690acda`. Голова `origin/main` на момент аудита — `3d53c7fc5d100fd0256e7d3a9afb3c5e0fb67f64`.

| Подсистема | PR | Голова | База PR | Реализация и проверка |
| --- | --- | --- | --- | --- |
| Публикация каталога | [#50](https://github.com/deylon999/admitflow/pull/50) | `38649c6` | `main` | Интеграционная база. Проверка повторного импорта из оригиналов и публичного API |
| Инвентаризация | [#54](https://github.com/deylon999/admitflow/pull/54) | `56c69ce` | `docs/kan-227-audit` | Национальный отчёт, поиск кандидатов, диагностика. Официальная выдача подтверждается отдельно |
| Каталог, история, исторические датасеты | [#61](https://github.com/deylon999/admitflow/pull/61) | `76c7d4c5e47a14d8857a65614106edd171cfacb6` | `feat/kan-218-acceptance` | Ветка содержит raw-оригиналы и дополнительную миграцию 0018. Сверка контракта и выборочная интеграция проверяемых коммитов |
| Пять дополнительных голов | [#73](https://github.com/deylon999/admitflow/pull/73) | `589dc97` | `feat/kan-218-acceptance` | Отдельный манифест и экстракторы. Нужен повторный импорт с доступными оригиналами |
| События | [#62](https://github.com/deylon999/admitflow/pull/62) | `7f40ac1` | `feat/kan-224-discovery-ui` | История и подписки, проверка PostgreSQL |
| Доставка | [#63](https://github.com/deylon999/admitflow/pull/63) | `84b7eba` | `feat/kan-230-notification-events` | Настройки, очередь и SMTP |
| Доставка E2E | [#64](https://github.com/deylon999/admitflow/pull/64) | `3f942e8` | `feat/kan-230-notification-delivery` | Изоляция владельцев и отказ SMTP |
| DTO уведомлений | [#65](https://github.com/deylon999/admitflow/pull/65) | `d3a0c13` | `feat/kan-230-notification-e2e` | Фильтры и read-state |
| Интерфейс | [#66](https://github.com/deylon999/admitflow/pull/66) | `9847c7f` | `feat/kan-231-notification-contract` | React v3, настройки и центр уведомлений |
| Браузер | [#67](https://github.com/deylon999/admitflow/pull/67) | `8f1503c` | `feat/kan-231-notification-ui` | Завершение стека, настоящий FastAPI и Chromium |
| Безопасность | [#68](https://github.com/deylon999/admitflow/pull/68) | `f7458ca` | `main` | Backup, reverse proxy, образы. Проверить восстановление на отдельной БД |
| React API, UX | [#69–72](https://github.com/deylon999/admitflow/pull/69) | `a0680c2`, `0198153`, `e87925d`, `5999d4d` | `main` → `feat/kan-222-real-api-integration` → `fix/kan-213-responsive` → `fix/kan-213-accessibility` | Отдельный стек UI. Включение зависит от сценариев общей сборки |

## Контракт ML

Сверено с [документацией наборов #61](https://github.com/deylon999/admitflow/blob/76c7d4c5e47a14d8857a65614106edd171cfacb6/ml/README.md) и паспортом исторических результатов на том же SHA.

| Поле | Backend | ML #61 | Совместимость и проверка |
| --- | --- | --- | --- |
| University ID | `Campaign.university_id` | `universityId` в паспортах, числовой `registry_id` в мониторинге | Для мониторинга требуется явный справочник MICCEDU, с отдельной проверкой филиала |
| Program ID | `Program.id` и публичный идентификатор выдачи | Код/профиль или агрегат вуза | Требуется подтверждённое соответствие. Код повторяется между вузами и формами |
| Competition Group ID | `CompetitionGroup.id`, официальный код scoped to campaign | Для cutoff-пилотов стабильный ID отсутствует | Без соответствия нельзя соединять с историей позиций. Проверка связей через `app.catalog.kan227_handoff` |
| Campaign/year | ID кампании и `Campaign.year` | Год кампании либо отдельный `admission_year` для MICCEDU | Совместимо по году кампании. Edition хранится отдельно |
| Study form | `study_form` группы, nullable у неполного факта | Явная форма источника или пропуск | Нормализовать только подтверждённые значения |
| Funding | `funding` группы | Финансирование явное либо в заголовке агрегата | Требуется словарь признаков по источнику. Пропуски сохраняются |
| Quota/category | `category` группы | Исходная колонка, scoped категория или пропуск | Требуется явное подтверждение квоты. Суммарный бюджет не подменяет общий конкурс |
| Snapshot ID | `SourceSnapshot.id` | В пилотах проходных баллов отсутствует | Идентификатор снапшота назначает штатный publisher |
| Revision ID | `ProgramCatalogRevision.id` | ID нет, паспорт хранит SHA артефакта | Хранить оба поля раздельно. Тест handoff считает факты только активных публикаций |
| Дата результата | `publication_date` каталога или `source_updated_at` списка | Есть у части приказов, отсутствует в части cutoff-пилотов | Сохранять `null`, если дата не установлена. Fetch time отдельный |
| Source URL | URL документа / URL источника и итоговый URL | `source_url` или URL в паспорте | Совместимо при однозначном происхождении |
| Original SHA-256 | `original_sha256` каталога, `payload_hash` списка | SHA страницы/PDF и отдельный SHA производного файла | Сверять SHA по одинаковым байтам |
| Provenance | Тип источника, версия адаптера, оригинал и проверка | Паспорт, таблица и исходная колонка | Сохранять обе цепочки происхождения |
| Verification | Верификация ревизии и полнота опубликованного списка | Паспорт с нулём подтверждённых training groups | Обучение и совместимость контрактов требуют отдельного подтверждения |

**ML REVIEW — AWAITING CONFIRMATION.**

## Репетиция приёмки

Кандидат кода `df2bbaad3cd0a77188c47c8f658bd07517d9e220` включает #54, #73, стек #62–67, #68, историю позиций и сверку метаданных пяти записей каталога из #61. Миграция 0018 из #61 использует тот же номер, что и уже существующая миграция избранного. Изменения отдельного интервала обновления из #61 требуют согласования контракта T347 и отдельной миграции. Историю и правку манифеста перенесли отдельными авторскими коммитами. Проверенные байты оригиналов хранятся вне интеграционной ветки.

Два прогона манифеста в чистой PostgreSQL 17 использовали 313 review. Опубликованы 107 ревизий, все 107 повторов вернули `unchanged`. У 199 записей отсутствует локальный оригинал с нужным SHA-256, ещё у 7 не подтверждён статус review. Для кампании 2026 API вернул 1 835 программ и 3 878 групп каталога в 36 из 785 головных вузов. Порог в 471 вуз требует ещё 435. Число программ включает две архивные карточки СГУ. В первом прогоне 100 публикаций, 33 вуза и 1 675 программ. Пять отклонённых review исправлены сверкой канонических URL ТюмГУ и ИвГУ, ещё два review МГУ получили подтверждённый статус из #61.

| Официальный список | Кампания и тип | Результат |
| --- | --- | --- |
| [БГУ, 08.03.01](https://bgu.ru/abitur/bach/rating.aspx) | 2026, архив | 109 строк, 20 мест. SHA-256 `e444a52cbf6f718e290921479d22181dccb8f235a584728f237cc967fb9cc541` |
| [СГУ, 4576](https://www.sgu.ru/svodka/4576) | 2026, архив | 453 строки, 24 места. SHA-256 `23837c01a749a21fbec00340ab10a5a3357df3b0bdc39f8196f5fee22256923a` |
| [СГУ, 4588](https://www.sgu.ru/svodka/4588) | 2026, профиль архива | Адаптер отклонил ответ с `invalid_format` |
| [УИФР, 110420-10-0](https://uifr.ru/abitur/bachelor/competition/ekonomika_10.html) | 2026, профиль архива | Адаптер отклонил ответ с `invalid_format` |

У двух опубликованных списков официальная дата обновления отсутствует. Оба исходника повторно воспроизведены без сети под теми же идентификаторами снимков внутри тестовой БД, API вернул опубликованный снимок и историю. В реестре 15 аттестованных архивных профилей, четыре из них получили операторскую проверку в этой репетиции. Покрытие живых списков по этой репетиции — 0. **REAL SNAPSHOT PAIR — NOT VERIFIED.** Для такой проверки владельцы источников должны предоставить две разрешённые оригинальные публикации с датами одной конкурсной группы.

Контрольный restore каталога и двух официальных архивов выполнен в отдельной БД. Совпали содержимое 50 таблиц, 23 690 строк, 1 833 канонические программы, 3 879 групп после добавления архивной группы БГУ, два снимка и Alembic 0022. Сверен SHA-256 51 raw артефакта. SHA-256 дампа `9f096664f11665ea9cd21e080b079d4d35d69de4144792f073d2c46ea36e5388`. Отдельная репетиция `rehearse_postgres_restore.py --archive-sgu` отклонила повреждённый дамп и raw. Штатный сценарий `check_production_backup.sh` проверил сохранение предыдущей копии при сбое захвата raw и параллельной ротации.

## Release acceptance matrix

Локальные результаты ниже относятся к указанным SHA. Окончательный результат GitHub Actions для головы интеграции фиксируется в PR. [PR #74 и проверки](https://github.com/deylon999/admitflow/pull/74/checks)

| Требование | Подсистема | SHA | Проверка | Результат | Evidence | Владелец | Блокер |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Контракт #61 сверён | ML | `a919a81` | ORM, DTO и ML-паспорта | PASS | Таблица контракта выше | Backend | — |
| Командное согласование ML | ML | `df2bbaa` | Ревью инженером | BLOCKED | ML REVIEW — AWAITING CONFIRMATION | ML-инженер | Подтверждение карты полей, scope и временной границы |
| Импорт каталога | KAN-218 | `df2bbaa` | Штатный импортер, PostgreSQL | PASS | 107 опубликованных ревизий | Backend | Полный replay требует оставшихся оригиналов и review |
| Идемпотентность и атомарность | KAN-218 | `df2bbaa` | Повторный импорт и PostgreSQL regression | PASS | 107 unchanged, 157 профильных тестов | Backend | — |
| Публичные карточки и каталог | KAN-218 | `df2bbaa` | FastAPI TestClient и Compose smoke | PASS | Каталоги вузов, программ, detail и coverage | Backend | — |
| Достаточное покрытие | KAN-218 | `df2bbaa` | Национальный отчёт 2026 | FAIL | 36 / 785 при пороге 471 | Владелец KAN-218 | 435 голов до порога на воспроизведённых данных |
| Проверенные adapters | KAN-227 | `df2bbaa` | Worker и повторный импорт исходных байт | PASS | Два архива, два отклонённых ответа | Владелец источников | Остальные профили требуют сетевой проверки и доступных страниц |
| История и сравнение | KAN-229 | `6838f2e` | Browser contract и серверные fixtures | PASS | История привязана к группе и источнику | Backend | — |
| Реальная пара датированных снимков | KAN-229 | `df2bbaa` | Сверка групп и дат | BLOCKED | Два архива разных групп, обе даты обновления неизвестны | Владельцы источников | Два оригинала одной группы с подтверждёнными датами |
| События, inbox и фильтры | KAN-230/231 | `6a7340b` | Нативный Chromium на PostgreSQL | PASS | 21 тест, включая публикацию события и два аккаунта | Backend/Frontend | — |
| Два аккаунта изолированы | KAN-231 | `6a7340b` | Сценарий двух владельцев и двух гостей | PASS | Native E2E | Backend/Frontend | — |
| Read/unread | KAN-231 | `6838f2e` | Reload, второй браузерный контекст, повтор HTTP записи | PASS | Native E2E и account regression | Backend/Frontend | — |
| Preferences и consent | KAN-230/231 | `6a7340b` | Native E2E | PASS | Save, reset, consent и недоступная частота | Backend/Frontend | Внешний SMTP требует контролируемого ящика |
| Локальная security regression | KAN-240 | `df2bbaa` | API, fetcher, PostgreSQL, Compose | PASS | 102 профильных теста с обязательной PostgreSQL | Backend | Проверка периметра на HTTPS-стенде остаётся открытой |
| Backup | KAN-240 | `df2bbaa` | PostgreSQL dump и SHA-256 | PASS | Операторская проверка и дамп интеграционной БД | Backend | — |
| Restore | KAN-240 | `df2bbaa` | Отдельная БД и сравнение всех строк | PASS | 50 таблиц, 51 raw артефакт, два архивных снимка | Backend | — |
| HTTPS staging | KAN-240 | — | TLS, cookie и внешний auth | BLOCKED | HTTPS STAGING — BLOCKED: ACCESS NOT PROVIDED | Владелец стенда | URL стенда и доступ к тестовым аккаунтам |
| PostgreSQL full suite | Backend | — | `pytest --require-postgres` | NOT VERIFIED | Точный SHA и итог в PR #74 | Backend | — |
| Chromium native | Frontend | `6a7340b` | FastAPI + PostgreSQL | PASS | 21 тест | Frontend | — |
| GitHub Actions | Release | — | Обязательные jobs текущей головы PR | NOT VERIFIED | Проверки PR #74 | Backend/Team Lead | Успех всех jobs для итоговой головы |

## Воспроизведение

На голове [интеграционной ветки](https://github.com/deylon999/admitflow/pull/74) создать запасную PostgreSQL 17. Для backend-тестов использовать отдельную БД с именем `admitflow_test*`. Оригиналы разместить вне Git под именем SHA-256 с расширением формата. Перед публикацией сверить соответствие конкретной ревизии манифеста.

```bash
# backend, DATABASE_URL указывает на чистую интеграционную БД
python -m alembic heads
python -m alembic upgrade head
python -m alembic check
python -m app.catalog_import
python -m app.program_catalog_import --raw-directory /private/originals --raw-store /private/raw
python -m app.catalog.kan227_handoff --output /private/handoff.json
# Дважды выполнить импорт, сверить published и unchanged. Неполный комплект даёт ненулевой exit code.

# backend, TEST_DATABASE_URL указывает на отдельную тестовую PostgreSQL
python -m pytest -q --require-postgres

# frontend
npm ci
npm run lint
npm run typecheck
npm run build
npm test
AUTH_BROWSER_E2E=1 AUTH_TEST_BROWSER=chromium node scripts/test.mjs

# корень
python scripts/qa/rehearse_postgres_restore.py --archive-sgu --output test-results/restore.json
python scripts/check_doc_links.py
python scripts/roadmap.py --check
```
