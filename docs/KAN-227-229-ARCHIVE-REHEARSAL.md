# KAN-227 и KAN-229 · репетиция архивных списков

Проверенная основа — [PR #74](https://github.com/deylon999/admitflow/pull/74) на `7279984ad45cc35e18284d554dfb6aee999d48c8`. Инвентаризация [PR #54](https://github.com/deylon999/admitflow/pull/54) уже входит в эту голову. Результат опубликован в зависимом [Draft PR #75](https://github.com/deylon999/admitflow/pull/75).

## Реестр источников

Все кандидаты относятся к кампании 2026. По [исходному аудиту](KAN-227-AUDIT.md) в репозитории есть 15 аттестованных HTML-профилей для пяти вузов. Ниже восемь проверенных источников и документов. Для чтения точного scope профилей и воспроизведения инвентаризации используется `python scripts/qa/audit_kan227.py`.

| Вуз и ID | Группа, программа и scope | Официальный источник | Дата списка | SHA-256 оригинала | Статус и недостающее условие |
| --- | --- | --- | --- | --- | --- |
| Байкальский государственный университет, `miccedu-12` | `bgu-2026-080301-contract`, официальный `14629-contract-full-time`, 08.03.01, очная, договор, общий | [БГУ](https://bgu.ru/abitur/bach/rating.aspx) | — | `e444a52cbf6f718e290921479d22181dccb8f235a584728f237cc967fb9cc541` | VERIFIED_AND_PUBLISHED, DATE_UNVERIFIED. Есть один оригинал |
| СГУ имени Н. Г. Чернышевского, `sgu-saratov` | `sgu-2026-4576`, официальный `4576`, 02.03.03, очная, бюджет, общий | [СГУ 4576](https://www.sgu.ru/svodka/4576) | — | `23837c01a749a21fbec00340ab10a5a3357df3b0bdc39f8196f5fee22256923a` | VERIFIED_AND_PUBLISHED, DATE_UNVERIFIED. Есть один оригинал |
| СГУ, `sgu-saratov` | `sgu-2026-4588`, официальный `4588`, 09.03.04, очная, бюджет, общий | [СГУ 4588](https://www.sgu.ru/svodka/4588) | — | `ea3c164f0b3dd5bf663804a6049803a15d1171ef5ea272d546a3e13245db4c07` | INVALID_FORMAT, существующий HTML-адаптер отклоняет сохранённый ответ |
| Уральский институт фондового рынка, `miccedu-110420` | `section-110420-10-0-2026`, официальный `10-0`, экономика, очно-заочная по профилю, договор, общий | [УИФР](https://uifr.ru/abitur/bachelor/competition/ekonomika_10.html) | — | `a8190a4098a8d8f43246a44e99a991f202d206e1cc943ca88c445700cd9177be` | INVALID_FORMAT, существующий секционный HTML-адаптер отклоняет сохранённый ответ |
| ГУАП, `guap-spb` | `guap-2026-math-contract`, официальный `1-1-1-3-1-f`, 01.03.02, очная, договор, общий | [ГУАП](https://priem.guap.ru/bach/rating/list_1_1_1_3_1_f) | — | — | SOURCE_BLOCKED, тайм-аут, байты не получены |
| МИЭПП, `miccedu-1881` | `section-1881-52-0-2026`, официальный `52-0`, 37.03.01, очная, договор, общий | [МИЭПП](https://www.miepl.ru/abitur/priemnaya-kampaniya-na-2026-2027-uchebnyy-god/bachelor/competition/37.03.01-psihologiya----obrazovatelynaya-programma---psihologicheskoe-konsulytirovanie_52.html) | — | — | SOURCE_BLOCKED, тайм-аут, байты не получены |
| Московская государственная консерватория, `miccedu-1647` | Группа, программа, форма, финансирование и квота не сверены | [PDF 27 июля](https://www.mosconsv.ru/upload/images/Documents/Priem/2026/spiski_2707.pdf) | 27.07.2026 по [индексу](https://www.mosconsv.ru/ru/eventdet/203669), scope не подтверждён | — | SOURCE_BLOCKED, локальная загрузка не завершилась. Для публикации нужен проверенный PDF-декодер конкурсного списка |
| Московская государственная консерватория, `miccedu-1647` | Группа, программа, форма, финансирование и квота не сверены | [PDF 28 июля](https://www.mosconsv.ru/upload/images/Documents/Priem/2026/Spiski_2807.pdf) | 28.07.2026 по [индексу](https://www.mosconsv.ru/ru/eventdet/203669), scope не подтверждён | — | SOURCE_BLOCKED, локальная загрузка не завершилась. Для публикации нужен проверенный PDF-декодер конкурсного списка |

**KAN-229 REAL OFFICIAL PAIR — NOT VERIFIED.** БГУ и СГУ представляют разные конкурсные группы, официальных дат у доступных оригиналов нет. По Московской консерватории для решения нужны байты двух PDF через защищённое хранилище, их SHA-256 и одинаковая секция в обоих документах с установленной идентичностью в каталоге.

## PostgreSQL и API

В изолированной PostgreSQL 17.11 с Alembic 0022 два повторно проверенных архива прошли через существующие адаптеры `reviewed-filtered-table-v1` и `reviewed-html-table-v2`. Первый проход создал две версии, повтор вернул те же ID, указатели публикации сохранились. По каждому списку API вернул один исторический снимок, а проверка уникальности дала 109 и 453 строки соответственно, при 20 и 24 местах. `GET /api/v1/competitions/{groupId}` и `/rows` вернули 200. Результат — 2 пригодных источника, 2 адаптера, 2 архивных снимка, 2 группы, 0 живых снимков. Шесть остальных кандидатов не опубликованы. Даты скачивания сохранены отдельно от дат источника.

После `python -m alembic upgrade head` и `python -m alembic check` в каталоге `backend`, из корня:

```sh
python scripts/qa/replay_kan227_captures.py --originals /private/source-originals --destination /private/replay-store
```

Команда использует `DATABASE_URL` одноразовой локальной базы `admitflow_kan227_*` и отдельный `SOURCE_IDENTITY_KEY`. Для повторных запусков на той же базе нужен неизменный ключ. Оригиналы хранятся по SHA-256 в приватном RawStore. Для тестов публикации, отката, изоляции и истории используется `pytest --require-postgres` из `backend` с одноразовой `TEST_DATABASE_URL`.

## История, браузер и передача ML

API истории возвращает `sourceUpdatedAt` каждой версии отдельно от `fetchedAt`. Chromium с реальным FastAPI и PostgreSQL проверяет карточку СГУ, ссылку на оригинал, конкурсный список, первую страницу из 50 строк и историю из одного снимка. Для повторения запустите в `backend` с импортированной базой `python -m uvicorn app.main:app --host 127.0.0.1 --port 55303`, затем в `frontend` выполните `npm run build` и `node scripts/replay-archive-browser.mjs`. Нативный Chromium дополнительно прошёл 21 проверку аккаунта, включая уведомления, настройки и изоляцию пользователей. Тест PostgreSQL истории с двумя версиями использует синтетическую фикстуру. Она подтверждает контракт API и не считается покрытием источника.

[Манифест девяти review](sources/kan-218-pr74-ml-handoff.json) подготовлен для ML по закреплённому SHA. Сверка опубликованной базовой БД подтвердила 353 активных ревизии. Контроль первого и повторного импорта из #74 — 353 published / 353 unchanged. Контроль KAN-232 — 0 допустимых целей. [PR ML-инженера #61](https://github.com/deylon999/admitflow/pull/61). Подтверждение получения манифеста ожидается.

**HTTPS STAGING BLOCKED.** Для smoke test нужны URL тестового HTTPS-стенда и доступ. Итоговый запуск GitHub Actions указан в [проверках Draft PR](https://github.com/deylon999/admitflow/pull/75/checks).
