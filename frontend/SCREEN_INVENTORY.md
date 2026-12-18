# Реализованные маршруты AdmitFlow

| Страница | URL | Статус |
|---|---|---|
| Лендинг | `/` | Реализован |
| Каталог вузов | `/universities` | Реализован |
| Вуз СГУ | `/universities/sgu-saratov` | Реальный API, стабильный ID |
| Каталог программ | `/programs` | Реализован |
| Страница программы | `/programs/sgu-2026-4588` | Реальный API, кампания 2026 |
| Аналитика ЕГЭ | `/ege-analytics` | Нет feature API; opt-in demo, без серверного успеха |
| Как работает прогноз | `/how-it-works` | Реализован |
| FAQ | `/faq` | Реализован |
| Вход | `/auth/login` | Live API, серверная проверка account session; opt-in Demo отдельно |
| Регистрация | `/auth/register` | Live API, подтверждение email обязательно; SMTP external gate |
| Восстановление | `/auth/recovery` | Live API, одноразовая ссылка; SMTP external gate |
| Обзор кабинета | `/app` | Конкурсные подписки, профиль аккаунта и избранные программы |
| Профиль | `/app/profile` | Live API: аккаунт, профиль, баллы ЕГЭ, согласие; demo сохранён |
| Подбор по ЕГЭ | `/app/forecast` | Live API: опубликованные требования, состояния «подходит / не подходит / недостаточно данных»; demo отдельно |
| Результат прогноза | `/app/forecast/example` | Нет feature API; opt-in demo, без серверного успеха |
| Объяснение прогноза | `/app/forecast/method` | Нет feature API; opt-in demo, без серверного успеха |
| Трекер направлений | `/app/watchlist` | Live subscriptions; localStorage только в opt-in demo |
| Добавить направление | `/app/watchlist/add` | Live groups → lookup → подтверждение подписки |
| Конкурсный список | `/app/competitions/mtuci-se` | Live ID lookup/не найдено; demo только при opt-in |
| Анализ конкуренции | `/app/competitions/mtuci-se/competitors` | Исторический design ID: Unsupported/opt-in Demo; реальные group ID используют существующий summary API |
| Избранные программы | `/app/favorites` | Гость в браузере или аккаунтное API |
| Сравнение | `/app/compare` | Публичные программы, восстановление из `?compare=id1,id2` |
| История | `/app/history` | Live private changes; loading/empty/error/retry |
| Уведомления | `/app/notifications` | Live private changes, без вымышленных событий |
| Настройки | `/app/settings` | Live API: тема, уведомления, согласия и удаление данных; demo отдельно |
| Источники данных | `/app/sources` | Live coverage, архив отдельно от свежего импорта |
| Пустое состояние | `/app/states/empty` | Нет feature API; opt-in demo, без серверного успеха |
| Ошибка данных | `/app/states/error` | Нет feature API; opt-in demo, без серверного успеха |
| Успешное сохранение | `/app/states/success` | Нет feature API; opt-in demo, без серверного успеха |
| 404 | `/not-found` | Реализован |

**30 URL в комплекте, включая 4 сценарных/ошибочных и 3 страницы авторизации.**

Все страницы открываются в React-приложении. Устаревшие статические HTML-превью
удалены; эталон дизайна хранится в исходном sibling-проекте и Git-истории.
Каталог поддерживает динамические ID; demo остаётся только на явно
неподключённых или публичных маршрутах.

## Контроль доступа

- Публичные маршруты: `/`, каталог, карточки вузов и программ, `/ege-analytics`,
  `/how-it-works`, `/faq`.
- Гостевые разделы `/app`, `/app/watchlist`, `/app/watchlist/add`, `/app/history`,
  `/app/notifications`, `/app/competitions`, `/app/sources` используют явную
  гостевую сессию и не требуют аккаунт.
- `/app/favorites` доступен гостям в локальном режиме. Перенос в аккаунт подтверждается отдельно. `/app/compare` читает публичный каталог.
- Аккаунт-маршруты `/app/profile` и `/app/settings` при отсутствии входа
  перенаправляют на `/auth/login?next=...`; после входа возврат идёт только на
  локальный не-auth путь. `?mode=demo` не отключает эту проверку.
- `/auth/verify` и `/auth/reset` работают только с одноразовой ссылкой из письма.

Дополнительный алиас списка конкурсов — /app/competitions. Страница
/app/competitions/{id} использует group ID, /app/watchlist/{id} — subscription ID.
Профиль, баллы ЕГЭ, предпочтения и согласия хранятся в PostgreSQL отдельно для
каждого аккаунта; другой владелец не может прочитать или изменить эти записи.
Текущие маршруты определены в [App.tsx](src/App.tsx).

Технические маршруты /auth/verify и /auth/reset читают токен из fragment
письма, удаляют его из URL и хранят в памяти до отправки или ухода со страницы.
Подтверждение выполняется явным действием.
