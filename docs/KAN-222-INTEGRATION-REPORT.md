# KAN-222 · Интеграция React v3

База самостоятельных правок — `main@3d53c7f`, Alembic `0018`. #55 принёс backend избранного и сравнения. #56–#60 вошли в промежуточные ветки. Стек #62–#67 и независимый #68 открыты. Интеграционная база для готовых избранного, сравнения, персональной подборки и центра уведомлений — #67 на `8f1503c`, Alembic `0022`. Проверка объединённого дерева выполняется отдельно, компоновка не меняет опубликованные ветки.

Исторический список содержит 29 примеров URL. Роутер на main обслуживает ещё 5 позиций: подтверждение и сброс, индекс конкурсов, покрытие и карточку подписки. Итого 33 шаблона и общий экран 404. Стек добавляет избранное, поэтому финальная матрица содержит 35 позиций. Динамические ID считаются как один шаблон. Демо-варианты с query используют те же маршруты. Категория STATIC выделена для страниц с редакционным содержимым.

## Маршрутная матрица

В колонке «До» зафиксировано поведение main. «Цель» описывает объединённый вариант. LOCAL — самостоятельная ветка KAN-222. FULL — приёмка с #67. Smoke проверяет открытие, обновление, навигацию и ошибки без подмены API.

| Route | Component | До и источник | API | Пробел | Цель | Test | PR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| / | LandingPage | MOCK, проценты и калькулятор | coverage | Фальшивый расчёт | LIVE, публичные факты и переход к проверке ЕГЭ | landing, smoke | LOCAL |
| /universities | UniversityCatalog | LIVE, публичный справочник | catalog/universities | — | LIVE | catalog, smoke | LOCAL |
| /universities/:id | UniversityPage | LIVE, карточка вуза | catalog/universities/:id | — | LIVE | catalog, smoke | LOCAL |
| /programs | ProgramsCatalog | LIVE, опубликованная выдача | catalog/programs | — | LIVE | catalog, smoke | LOCAL |
| /programs/:id | ProgramDetail | LIVE, опубликованная программа | catalog/programs/:id | Избранное в стеке | LIVE | catalog, favorites | FULL |
| /ege-analytics | ExamAnalytics | UNAVAILABLE, отдельное демо | — | Нет верифицированной аналитики | UNAVAILABLE | smoke, demo | LOCAL |
| /how-it-works | HowItWorks | PARTIAL, текст о прогнозе | — | Копирайт описывает недоступную модель | STATIC | smoke | LOCAL |
| /faq | FaqPage | STATIC, справка | — | Уточнить границы прогнозов | STATIC | smoke | LOCAL |
| /auth/login | AuthPage | LIVE, серверный вход | auth/login, auth/session | — | LIVE | auth, smoke | LOCAL |
| /auth/register | AuthPage | LIVE, сервер и письмо | auth/register, auth/verification/request | Внешний SMTP требует приёмки | LIVE, честные ошибки | auth, smoke | LOCAL |
| /auth/recovery | AuthPage | LIVE, сервер и письмо | auth/recovery/request | Внешний SMTP требует приёмки | LIVE, честные ошибки | auth, smoke | LOCAL |
| /auth/verify | EmailActionPage | LIVE, одноразовая ссылка | auth/verification/confirm | Без токена информационное состояние | LIVE | auth, smoke | LOCAL |
| /auth/reset | EmailActionPage | LIVE, одноразовая ссылка | auth/recovery/confirm | Без токена информационное состояние | LIVE | auth, smoke | LOCAL |
| /app | LiveDirections | LIVE, подписки и профиль | subscriptions, account/profile, notification feed | Обзор уведомлений и избранное в стеке | LIVE | auth, notifications, smoke | FULL |
| /app/profile | LiveProfilePage | LIVE, данные аккаунта | account/profile | — | LIVE | auth, CSRF, smoke | LOCAL |
| /app/forecast | ExamMatchPage | PARTIAL, первая страница каталога | catalog/match, catalog/programs/:id | Ссылка на программу вне страницы игнорируется | LIVE, точечный запрос и честный объём проверки | matching, smoke | LOCAL |
| /app/forecast/example | ForecastResult | UNAVAILABLE, отдельно демо | — | Нет модели и inference | UNAVAILABLE | demo, smoke | LOCAL |
| /app/forecast/method | ForecastMethod | UNAVAILABLE, отдельно демо | — | Нужна информация об опубликованных правилах | STATIC, общая справка | smoke | LOCAL |
| /app/watchlist | LiveDirections | LIVE, подписки гостя | subscriptions | — | LIVE | API, smoke | LOCAL |
| /app/watchlist/add | LiveAdd | LIVE, поиск и подтверждение | groups, sources/:id/lookup, subscriptions | — | LIVE | API, smoke | LOCAL |
| /app/watchlist/:id | LiveDirections | LIVE, подписки гостя | subscriptions | Недоступный ID и гость без сессии | LIVE, честное отсутствие | API, smoke | LOCAL |
| /app/competitions | CompetitionsIndex | LIVE, опубликованные группы | groups | — | LIVE | API, smoke | LOCAL |
| /app/competitions/:id | CompetitionPage | LIVE, опубликованный снимок | competitions/:id, rows | Исторический MTUCI доступен в demo | LIVE, без fallback | API, smoke | LOCAL |
| /app/competitions/:id/competitors | CompetitorsPage | PARTIAL, исключение MTUCI | competitions/:id, summary | Исторический ID обходит реальный запрос | LIVE, demo только по query | API, smoke | LOCAL |
| /app/favorites | FavoritesPage | В main отсутствует | account/favorites, каталог | UI уже в KAN-225 | LIVE, гость локально, аккаунт на сервере | favorites, smoke | FULL |
| /app/compare | ComparisonPage | UNAVAILABLE в main, отдельно демо | catalog/compare | Реальный UI уже в KAN-225 | LIVE, публичные данные 2–4 программ | favorites, smoke | FULL |
| /app/history | LiveEvents | LIVE, история гостя | changes | — | LIVE | source, smoke | LOCAL |
| /app/notifications | NotificationCenter | PARTIAL, legacy changes | notifications/query, account/notifications | Центр уже в #67 | LIVE, guest/account read state | notifications, smoke | FULL |
| /app/settings | LiveSettingsPage | LIVE, настройки аккаунта | account/profile, account/notification-preferences | Настройки почты уже в #67 | LIVE | auth, notifications, smoke | FULL |
| /app/sources | LiveSources | LIVE, покрытие источников | coverage | — | LIVE | smoke | LOCAL |
| /app/coverage | CoveragePage | LIVE, отдельные метрики | coverage/national | — | LIVE | smoke | LOCAL |
| /app/states/empty | StatusPage | UNAVAILABLE, демонстрация состояния | — | Стенд интерфейса | UNAVAILABLE, opt-in demo | smoke | LOCAL |
| /app/states/error | StatusPage | UNAVAILABLE, демонстрация состояния | — | Стенд интерфейса | UNAVAILABLE, opt-in demo | smoke | LOCAL |
| /app/states/success | StatusPage | UNAVAILABLE, демонстрация состояния | — | Стенд интерфейса | UNAVAILABLE, opt-in demo | smoke | LOCAL |
| /not-found | NotFound | STATIC, общий fallback | — | — | STATIC | navigation, smoke | LOCAL |

### Сводка

На main до изменения 20 LIVE, 4 PARTIAL, 1 MOCK, 7 UNAVAILABLE и 2 STATIC. В самостоятельной ветке 23 LIVE, 1 PARTIAL, 0 MOCK, 6 UNAVAILABLE и 4 STATIC. В объединённом варианте 26 LIVE, 0 PARTIAL, 0 MOCK, 5 UNAVAILABLE и 4 STATIC. Избранное, сравнение и настоящий центр уведомлений входят в последние три LIVE только вместе с уже подготовленным стеком. Недоступные производственные экраны — аналитика ЕГЭ, ML-прогноз и три стенда состояний.

### Источники и изоляция

На лендинге `GET /api/v1/coverage` поставляет четыре метрики реального покрытия. Прерванный запрос показывает ошибку и повтор. Живой подбор использует `GET /api/v1/catalog/programs/:id` для deep link и отправляет выбранную программу в `POST /api/v1/catalog/match`. Если явно заданная программа недоступна, форма не подменяет её всей выдачей. Общая проверка ограничена показанной выборкой, карточка любой опубликованной программы открывает точечную проверку. Ссылка на конкурсную аналитику использует `GET /api/v1/competitions/:id/summary` и честный 404 для исторического ID без снимка.

Существующие request, ResourceState, проверки DTO и аккаунтные guard-ы сохранены. Отменённый или сменивший параметры запрос подбора теряет своё состояние. Гость использует собственную серверную сессию. Аккаунтные данные доступны через существующую авторизацию, CSRF и правила очистки состояния. Cookies, API backend и миграции не менялись.

`/?mode=demo`, `/app/forecast?mode=demo` и другие явные демонстрации сохраняют оформление и примеры v3. Обычный лендинг показывает подтверждённое покрытие и действия с настоящими страницами. Статические методика и FAQ объясняют проверку требований и отсутствие готовой модели. Аналитика национального распределения ЕГЭ требует верифицированного источника и публичного контракта. Production SMTP и новые живые источники требуют отдельной операционной проверки.

### Приёмка и компоновка

- `npm run lint`, `npm run typecheck`, `npm run build` и `npm test` выполняются из frontend.
- `npm run test:auth` открывает маршрутную матрицу на настоящем FastAPI и изолированной PostgreSQL в Chromium, Firefox и WebKit. Дополнительно проверяются аккаунты, изоляция, избранное, подборка и уведомления. Снимки лендинга, каталога и формы ЕГЭ сохраняются в результатах Playwright на ширинах 390, 768 и 1440.
- Проверка Alembic на объединённой базе подтвердила единственный head `0022`. Проверки Compose и [исходного контракта](ARCHITECTURE.md) выполняются отдельно от внешних систем.
- Самостоятельные изменения публикуются от main. Проверенный стек [#67](https://github.com/deylon999/admitflow/pull/67) сохранён как зависимость. Временная ветка приёмки совмещает code-коммиты KAN-222 и #67 только локально. При наложении сохранились существующие comparison, favorites, notifications и проверки других задач. Опубликованный SHA, Actions и точные итоговые счётчики приведены в описании PR.
