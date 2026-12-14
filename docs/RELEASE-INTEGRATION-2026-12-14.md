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
