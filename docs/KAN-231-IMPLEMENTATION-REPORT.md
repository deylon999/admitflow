# KAN-231 · Центр уведомлений

## База и аудит API

`main` на `3d53c7f` содержит backend избранного #55. Следующие этапы KAN-225 и KAN-224 вошли в промежуточные ветки. KAN-230 остаётся открытым стеком. База KAN-231 — последний проверенный SHA PR #64 `8cc40064ad2365ef1d95c801adb882d5e7208ee9`. Базовый прогон включал 1 439 backend и 407 frontend проверок, три браузера по 16 сценариев и Alembic 0021. [PR #64](https://github.com/deylon999/admitflow/pull/64) · [Actions](https://github.com/deylon999/admitflow/actions/runs/47662116514)

| Требование | KAN-230 | Пробел | Изменение | Проверка |
| --- | --- | --- | --- | --- |
| Типы и выдача | Шесть типов, before/after, provenance, серверное упорядочивание и курсор | Объект и период не фильтруются | Общие SQL-фильтры objectId, createdFrom, createdThrough | PostgreSQL, OpenAPI |
| Read-state и счётчик | Аккаунтные read/read-all/count/clear | Гость требует локального read-state | Изолированное хранение по непривилегированному scope гостевой сессии | API и браузер |
| Настройки | GET/PUT, consent, off/instant/daily | Сброс | DELETE с восстановлением настроек по умолчанию и сохранением границы очистки | API и браузер |
| Частота и почта | supportsWeekly=false, smtpConfigured, notificationConsent | Требуется честное состояние в React | Недоступный weekly, статус подтверждения через auth/session | OpenAPI и браузер |

В обеих лентах `objectId` — публичный ID, `createdFrom` и `createdThrough` — включительные календарные даты UTC. Фильтры действуют на полную выдачу до ограничения размера страницы. `DELETE /api/v1/account/notification-preferences` возвращает настройки по умолчанию, прекращает email и сохраняет отсечку очищенной истории. Аккаунтные настройки in-app доступны без разрешения на email. Для активации почты действует отдельное согласие KAN-230.
