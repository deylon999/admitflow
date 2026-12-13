# KAN-218. Инвентаризация и проверенное пополнение каталога 2026

Срез 13 декабря 2026 года. Сверены `origin/main@3d53c7f` и `origin/feat/kan-218-acceptance@38649c6`. Интеграционный [PR #50](https://github.com/deylon999/admitflow/pull/50) остаётся открытым. Данные в [PR #61](https://github.com/deylon999/admitflow/pull/61) принадлежат zarbondo. Сверены фактические review ветки `friend-b@f9bd8e1` и веток `g1`–`g10`, включая изменения за общей базой. Ветку `friend-a` на origin не обнаружили. Назначение списка A взято из задания, поэтому свободный scope выбран в Batch D и региональном списке. В работу вошёл один набор из пяти доступных вузов с отдельным коммитом для каждого.

В материалах 75 позиций и 72 уникальных головных вуза. МГУ, СПбГУ и МФТИ повторяются в A и D. СПбГАСУ подтверждён по национальному каталогу как `miccedu-236`. В задании РГСУ указан как `miccedu-212`, но это РГГУ. РГСУ внесён в реестр под `miccedu-215`.

Из 72 вузов пять получили новые частичные review, девять уже представлены в пакете базы, 37 закреплены за другими исполнителями или списком A, по 18 подтверждён локальный блокер источника и три ожидают сверки документа.

## Покрытие по версиям

| Версия | 2026, головы | 2026, review / программных записей в пакете / групп | 2027, головы | 2027, review / программных записей / групп |
| --- | ---: | ---: | ---: | ---: |
| `origin/main@3d53c7f` | 1/785 | 1 / 2 / 0 | 1/785 | 1 / 2 / 0 |
| Интеграционная ветка `38649c6` | 78/785 | 293 / 4 020 / 9 992 | 2/785 | 3 / 4 / 0 |
| Ветка с новым набором | 83/785 | 310 / 4 279 / 10 499 | 2/785 | 3 / 4 / 0 |

Показатели относятся к содержимому пакета review каждого SHA. Зафиксированная базой оценка полной выдачи 2026 включает ещё две ранее загруженные архивные программы и две группы СГУ. Подтверждение актуального покрытия рабочей базы требует импорта интегрированного пакета. Национальный порог 471/785 остаётся открытым.

## Подтверждённые частичные review

Бюджет, платно и квоты в таблице — суммы по опубликованным числам включённых строк. Прочерк означает отсутствие опубликованного значения для всей выборки. Квоты входят в бюджет.

| Вуз | ID | URL и SHA-256 исходных байтов | Review | Записи | Группы | Бюджет | Платно | Особая | Отдельная | Целевая | Коммит |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| ЮФУ | `miccedu-337` | [Оригинал](https://sfedu.ru/www/stat_pages22.show?p=ABT/N8206/P) · `d7c8695bc2e3e31d241aa50d860257a69fb323149959a317b66951f9aed57e8d` | 3 | 54 | 0 | 1090 | 647 | 122 | 122 | 36 | `826183f` |
| Тверской государственный университет | `miccedu-287` | [Оригинал](https://tversu.ru/abitur/bachelor/) · `18cbdd6a37bd8a640d3183bf34e5f381ce1eecce39f1aaa295086cfb82147e55` | 4 | 50 | 182 | 1052 | 799 | 99 | 105 | 57 | `1b75dbb` |
| Калмыцкий государственный университет | `miccedu-92` | [Оригинал](https://kalmgu.ru/upload/medialibrary/214/zt5n80rdmvpjff26xh7lv05an1wks2sv.pdf) · `ebfa3626835dddde192507c22567da14eb131afd0d7b544db37e0ff590662cb1` | 4 | 40 | 156 | 778 | 352 | 92 | 92 | 126 | `e34128f` |
| Северо-Кавказский федеральный университет | `miccedu-266` | [Оригинал](https://ncfu.ru/upload/medialibrary/089/zp42h8xbv2xq5ar2xaefolf4setcfhqg/Prilozhenie-1-_1_.pdf) · `0e7f3b34184e48e1c2b778b36631ee6db2e71ff77dd20151280a3b4618bdc27e` | 1 | 48 | 169 | 1626 | — | 172 | 172 | 84 | `f413a2b` |
| Кубанский государственный технологический университет | `miccedu-108` | [Оригинал](https://kubstu.ru/data/struct/0042/%D0%9F%D0%BB%D0%B0%D0%BD%20%D0%BF%D1%80%D0%B8%D0%B5%D0%BC%D0%B0%20%20%D0%91%D0%90%D0%9A%20%D0%A1%D0%9F%D0%95%D0%A6%202026.pdf?cu5uqs) · `40e4a622d44a23e827ca0548a6c0f98be7e16e2ef081990bf132f62e521bcc65` | 5 | 67 | 0 | 1134 | 2191 | 127 | 127 | 119 | `c3e6488` |

Всего 17 review, 259 записей по формам, 223 различных сочетаний вуз / уровень / код / название и 507 групп.

- ЮФУ (`sfedu-rostov-plan-2026-v1`). 94 строки базового высшего образования, филиал в Новошахтинске и четыре строки Таганрога. Опубликованных итогов по ростовской выборке и отдельных конкурсов в таблице нет.
- Тверской государственный университет (`tversu-head-plan-2026-v1`). Общий итог для разных форм сверён по смежным строкам, общие места нескольких профилей принадлежат одной группе направления. Знак «-» означает отсутствие приёма по данному условию. Другие таблицы страницы исключены.
- Калмыцкий государственный университет (`kalmgu-head-plan-2026-v1`). Исключены разорванный между страницами профиль 35.03.07 и отдельная англоязычная строка 31.05.01 (100 платных). Данные по целевым местам взяты из итога по программе.
- Северо-Кавказский федеральный университет (`ncfu-stavropol-budget-2026-v1`). Исключены два филиала, разорванный профиль 44.03.05 (25 бюджетных), одна очно-заочная строка из-за противоречия заголовков и шесть строк специалитета под заголовком 2025/26. Платные места отсутствуют в документе.
- Кубанский государственный технологический университет (`kubstu-head-plan-2026-v1`). Итог головного вуза по исходным строкам — 1 134 бюджетных и 2 201 платное. Исключены 10 платных мест 15.03.04 с ограничением для граждан КНР и филиалы Армавира и Новороссийска. Отдельные конкурсы документом не описаны.

## Воспроизведение и интеграция

Оригиналы новых review сохранены в игнорируемом Git каталоге `backend/var/research/program-catalog` под именем SHA-256 с расширением формата. Штатный импорт сверяет оригинал, extractor и точный список программ. Для точечного повтора запустите модуль `app.program_catalog_import` из `backend/` с явным URL изолированной PostgreSQL, `--raw-directory`, приватным `--raw-store` и `--source` для каждого ключа из записей этих пяти вузов. PostgreSQL-репетиция использует схему Alembic `0017`.

Полная репетиция `scripts/qa/verify_program_catalog.py` требует ранее сохранённых оригиналов всей интеграционной ветки. Выполнена диагностически. Все 17 новых review опубликованы в изолированной базе PostgreSQL, повторный импорт вернул unchanged для каждого. API показал 259 записей за 2026 и ни одной за 2027 для этих пяти вузов. Набор каталога, импорта, KAN-227 и миграций прошёл 187 проверок. В полном прогоне публикации 287 записей базы получили catalog_raw_unavailable. Ещё девять review МГУ, СПбГУ, ЗабГУ, Курского и Хакасского госуниверситетов получили catalog_unreviewed_document из-за отсутствующего verification_status. Для них наличие review в пакете само по себе не подтверждает возможность публикации. Полное покрытие через API остаётся непроверенным. Интегратору потребуется частная копия оригиналов, повторная сверка при смене SHA, проверка полного пакета на итоговом head и обновление интеграционных сводок. T321 остаётся открытой.

Локальные сетевые проверки выполнялись 13 декабря около 20:05–20:23 МСК из Windows. Для таймаутов использовано две попытки по 10–12 секунд. Исторический HTTP 503 для ТПУ и ОмГУ не переносился автоматически. ТПУ и КубГУ уже присутствуют в #61. МГУ, ЮУрГУ и посадочная страница ЗабГУ локально не ответили, статус их имеющихся review сохранён. HTML Крымского ФУ отдал HTTP 200 и текущий SHA-256 `dfe39be12f6b2c662ed22d0fe4b338dcc067a7a5b17497b61656cd2332bd7949`, который отличается от SHA review ветки #61. Это требует повторной сверки владельцем ветки.

## Реестр

A — T3 «Друг А», D — Batch D, R — дополнительный региональный список. В графе источника у прежних review указан один из оригиналов для проверки, точные SHA и selection находятся в пакете. У ранее проверенных вузов статус отражает запись в интеграционной ветке. У остальных ссылка может обозначать обнаружение официального источника без воспроизводимой публикации.

| University ID | Вуз | Список | Назначение | Источник | Статус | Результат или следующий шаг |
| --- | --- | --- | --- | --- | --- | --- |
| `miccedu-1725` | МГУ | A, D | `acceptance` | [Review](https://cpk.msu.ru/files/2026/kcp_bak.pdf) | PARTIAL | 2 review, 84 записей и 313 групп в базе ветки. Импорт требует подтверждённого verification_status. |
| `miccedu-1771` | СПбГУ | A, D | `acceptance` | [Review](https://abiturient.spbu.ru/medialibrary/ru/2026/bac/bak_spec_prog_VI_2026.pdf) | PARTIAL | 2 review, 119 записей и 0 групп в базе ветки. Импорт требует подтверждённого verification_status. |
| `miccedu-161` | МФТИ | A, D | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-162` | НИУ МЭИ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-59` | НИТУ МИСИС | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-131` | МАИ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-148` | МГТУ «Станкин» | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-219` | РГУ нефти и газа им. Губкина | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-209` | РЭУ им. Плеханова | A | `friend-b` | [Review](https://www.rea.ru/mnt/sveden/document/priemDocLink/03_bak_plan_Mos.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-1767` | Финансовый университет | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-1783` | РАНХиГС | A | `friend-b` | [Review](https://www.ranepa.ru/upload/doc/pk/2026/%D0%A6%D0%B8%D1%84%D1%80%D1%8B_%D0%9F%D0%9B%D0%90%D0%A2%D0%9D%D0%AB%D0%95_%D0%9C%D0%95%D0%A1%D0%A2%D0%90_%D0%91%D0%90%D0%9A%20%D0%9C%D0%9E%D0%A1%D0%9A%D0%9E%D0%92%D0%A1%D0%9A%D0%98%D0%99_%D0%9A%D0%90%D0%9C%D0%9F%D0%A3%D0%A1.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-1758` | МГИМО | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-1792` | Первый МГМУ им. Сеченова | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-1595` | РНИМУ им. Пирогова | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-130` | МГЮА им. Кутафина | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-240` | СПбПУ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-1572` | Первый СПбГМУ им. Павлова | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-245` | СПбГУПТД | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-236` | СПбГАСУ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-1564` | СПбГУТ им. Бонч-Бруевича | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-213` | РГПУ им. Герцена | A | `friend-b` | [Review](https://herzen.spb.ru/upload/priem/%D0%9A%D0%A6%D0%9F%20%D0%BF%D1%80%D0%B8%D0%BB%D0%BE%D0%B6%D0%B5%D0%BD%D0%B8%202%20%D0%BF%D1%80%D0%B8%D0%BA%D0%B0%D0%B7.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-160` | МПГУ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-2183` | МГПУ | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-215` | [Российский государственный социальный университет](https://rgsu.net) | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. В исходном списке `miccedu-212` принадлежит РГГУ. |
| `miccedu-120111` | Московский Политех | A | `friend-a` по заданию | По назначению | IN PROGRESS ELSEWHERE | Список A. Подтвердить состояние у владельца, ветка на origin отсутствует. |
| `miccedu-294` | ТГУ | D | `friend-b` | [Review](https://info.abiturient.tsu.ru/sites/default/files/kcp_po_fakultetam_2026_v10.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-296` | ТПУ | D | `friend-b` | [Review](https://abiturient.tpu.ru/upload/medialibrary/9b9/f14oes6qr7pnzzxlwduvafdguuoacspm.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-295` | ТУСУР | D | — | [Запрос](https://abiturient.tusur.ru/upload/constructor/594/hxcj8rkl1arfaph5g2jatng8ru9wuotk.pdf) | SOURCE BLOCKED | Два таймаута соединения для PDF, два для страницы документов. План найден, байты не получены. |
| `miccedu-313` | УрФУ | D | — | [Запрос](https://urfu.ru/fileadmin/user_upload/urfu.ru/documents/applicant/2026/PLAN_priema_bakalavriat_20_01_2026.pdf) | SOURCE BLOCKED | Два таймаута соединения. Год и таблица оригинала не проверены. |
| `miccedu-1519` | КФУ | D | `friend-b` | [Review](https://admissions.kpfu.ru/wp-content/uploads/2026/06/plan_priema_2026_2027-bakalavriat-speczialitet-1.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-1520` | ДВФУ | D | — | [Запрос](https://postupi.dvfu.ru/) | SOURCE BLOCKED | Таймаут, затем HTTP 403 у входной страницы приёмной комиссии. |
| `miccedu-337` | ЮФУ | D | Эта ветка | [Оригинал](https://sfedu.ru/www/stat_pages22.show?p=ABT/N8206/P) | PARTIAL | Проверенные данные, коммит `826183f`. |
| `miccedu-170` | ННГУ | D | — | [Запрос](https://www.unn.ru/site/images/docs/priem/2026/Plan_priema/Pril_1_Plan_priema_2026_bakspec_1.pdf) | SOURCE BLOCKED | HTTP 301 с переходом с HTTPS на HTTP, оригинал по HTTPS не получен. |
| `miccedu-251` | Самарский университет | D | `friend-b` | [Review](https://ssau.ru/files/priem_doc/bachelor/2026/rasp_11_2026.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-198` | ПГНИУ | D | `acceptance` | [Review](https://psu.ru/files/docs/postupajushim/priem_bkl.pdf) | ALREADY REVIEWED | 4 review, 75 записей и 273 групп в базе ветки. |
| `miccedu-336` | ЮУрГУ | D | `friend-b` | [Review](https://abit.susu.ru/kcp-2026-27/) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-83` | Иркутский государственный университет | D | `acceptance` | [Review](https://isu.ru/Abitur/pk2026/bachelor/count_table/index.html) | ALREADY REVIEWED | 2 review, 116 записей и 395 групп в базе ветки. |
| `miccedu-27` | Бурятский государственный университет | D | `acceptance` | [Review](https://www.bsu.ru/abit/camp2026/bak2026/planbak2026/) | ALREADY REVIEWED | 4 review, 72 записей и 223 групп в базе ветки. |
| `miccedu-328` | ЗабГУ | D | `acceptance` | [Review](https://entrant.zabgu.ru/abitur/02%20-%20%D0%9A%D0%A6%D0%9F/%D0%9A%D0%A6%D0%9F%20%D0%B1%D0%B0%D0%BA%D0%B0%D0%BB%D0%B0%D0%B2%D1%80%D0%B8%D0%B0%D1%82%20%D0%BE%D1%87%D0%BD%D0%B0%D1%8F%20%D1%84%D0%BE%D1%80%D0%BC%D0%B0.pdf) | PARTIAL | 2 review, 41 записей и 138 групп в базе ветки. Импорт требует подтверждённого verification_status. |
| `miccedu-288` | ТОГУ | D | `acceptance` | [Review](https://togudv.ru/ru/applicant/count-reception-places/) | ALREADY REVIEWED | 5 review, 100 записей и 380 групп в базе ветки. |
| `miccedu-5` | АмГУ | D | — | [Запрос](https://amursu.ru/abitur/) | SOURCE BLOCKED | Два таймаута соединения, оригинал плана не получен. |
| `miccedu-1527` | СВФУ | D | — | [Запрос](https://www.s-vfu.ru/) | SOURCE BLOCKED | Два таймаута соединения. Найденный отдельно документ филиала не относится к головному вузу. |
| `miccedu-111` | КузГТУ | D | `friend-b`, `g5` | [Review](https://kuzstu.ru/abiturientu/priemnaya-kampaniya-2026/tsifri-priema/bakalavriat-spetsialitet-golovnoi-vuz/) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-184` | ОмГУ им. Достоевского | D | — | [Запрос](https://abit.omsu.ru/archive/files/abit/2026/bak/plan_priema_omgu_bak_2026.pdf) | SOURCE BLOCKED | Публичный PDF ОмГУ проиндексирован, две попытки получить оригинал завершились таймаутом. |
| `miccedu-109` | КубГУ | D | `friend-b`, `g5` | [Review](https://www.kubsu.ru/sites/default/files/insert/page/2026_places_b_b.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-113416` | Крымский федеральный университет | D | `friend-b`, `g9` | [Review](https://cfuv.ru/priem/bachelor/direction/) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-36` | ВолГУ | D | `friend-b` | [Review](https://volsu.ru/Abitur/%D0%9F%D0%BB%D0%B0%D0%BD%20%D0%BF%D1%80%D0%B8%D0%B5%D0%BC%D0%B0%20%D0%B1%D0%B0%D0%BA%D0%B0%D0%BB%D0%B0%D0%B2%D1%80%D0%B8%D0%B0%D1%82%202026__%D1%81%20%D0%BA%D0%B2%D0%BE%D1%82%D0%B0%D0%BC%D0%B8.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-266` | Северо-Кавказский федеральный университет | R | Эта ветка | [Оригинал](https://ncfu.ru/upload/medialibrary/089/zp42h8xbv2xq5ar2xaefolf4setcfhqg/Prilozhenie-1-_1_.pdf) | PARTIAL | Проверенные данные, коммит `f413a2b`. |
| `miccedu-217` | БФУ им. Канта | R | `friend-b` | [Review](https://kantiana.ru/upload/medialibrary/7a9/k0oy1rsu2dtnoxzl82ishw8vib4irc2m/BVO-KTSP-2026-S-KVOTAMI-19-IYUNYA.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-113437` | Севастопольский государственный университет | R | — | [Запрос](https://www.sevsu.ru/) | SOURCE BLOCKED | HTTP 403 на официальном входе. План головного вуза не получен. |
| `miccedu-64` | Дагестанский государственный университет | R | `friend-b` | [Review](https://www.dgu.ru/Abitur/Files/priem2026/normdoc/kcp_bc2026.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-327` | Чеченский государственный университет | R | — | [Запрос](https://www.chesu.ru/abitur/files/aza/pravila_priema_2026-2027.pdf) | NOT VERIFIED | Два таймаута при загрузке правил. Точный документ с разбивкой по программам ещё не найден. |
| `miccedu-85` | Кабардино-Балкарский государственный университет | R | `friend-b` | [Review](https://pk.kbsu.ru/wp-content/uploads/%D0%9A%D0%BE%D0%BD%D1%82%D1%80%D0%B0%D0%BA%D1%82_%D0%BA%D0%BE%D0%BB_%D0%BC%D0%B5%D1%81%D1%82_2026_%D0%91%D0%90%D0%9A_%D0%A1%D0%9F%D0%95%D0%A6_15.04.2026.pdf) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-267` | Северо-Осетинский государственный университет | R | `friend-b` | [Review](https://www.nosu.ru/programmy-vstupitelnyh-ispytanij/abiturientam/postuplenie/) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-92` | Калмыцкий государственный университет | R | Эта ветка | [Оригинал](https://kalmgu.ru/upload/medialibrary/214/zt5n80rdmvpjff26xh7lv05an1wks2sv.pdf) | PARTIAL | Проверенные данные, коммит `e34128f`. |
| `miccedu-1` | Адыгейский государственный университет | R | `friend-b`, `g5` | [Review](https://cloud.adygnet.ru/public.php/dav/files/wDGBoRg5ftfdwfS) | IN PROGRESS ELSEWHERE | Согласовать с автором отдельной ветки. |
| `miccedu-11` | Астраханский государственный университет | R | — | [Запрос](https://asu-edu.ru/news/19160-v-agu-utverdili-pravila-priema-na-2026-god.html) | NOT VERIFIED | Найдена официальная сводка. Таблица мест по программам пока не подтверждена. |
| `miccedu-187` | Оренбургский государственный университет | R | — | [Запрос](https://abiturient.osu.ru/) | SOURCE BLOCKED | Два таймаута соединения у приёмной комиссии 2026 года. |
| `miccedu-87` | КНИТУ-КАИ | R | — | [Запрос](https://abiturientu.kai.ru/obrazovatel-nye-programmy?ed=1) | NOT VERIFIED | HTTP 200 у каталога программ. Требуется сверить кампанию и план мест по условиям приёма. |
| `miccedu-330` | Чувашский государственный университет | R | — | [Запрос](https://abiturient.chuvsu.ru/normativnye-dokumenty) | SOURCE BLOCKED | HTTP 500 на странице документов. Полученный официальный PDF о платных местах имеет три страницы без текстового слоя. Нужен текстовый оригинал. |
| `miccedu-194` | Пензенский государственный университет | R | — | [Запрос](https://www.pnzgu.ru/Abitur/abitur_2026) | SOURCE BLOCKED | HTTP 403 при запросе официальной страницы приёма 2026. Таблица плана не получена. |
| `miccedu-306` | Ульяновский государственный университет | R | — | [Запрос](https://www.ulsu.ru/ru/abitur/) | SOURCE BLOCKED | Windows Schannel вернул CRYPT_E_REVOCATION_OFFLINE. |
| `miccedu-257` | Саратовский государственный технический университет | R | — | [Запрос](https://www.sstu.ru/upload/medialibrary/371/Kolichestvo-mest-BaSpets_s-kvotami.pdf) | SOURCE BLOCKED | Два таймаута соединения. Требуется оригинал таблицы по квотам. |
| `miccedu-70` | Донской государственный технический университет | R | — | [Запрос](https://abiturient.donstu.ru/) | SOURCE BLOCKED | HTTP 403. Найденный план филиала в Таганроге не относится к головному вузу. |
| `miccedu-108` | Кубанский государственный технологический университет | R | Эта ветка | [Оригинал](https://kubstu.ru/data/struct/0042/%D0%9F%D0%BB%D0%B0%D0%BD%20%D0%BF%D1%80%D0%B8%D0%B5%D0%BC%D0%B0%20%20%D0%91%D0%90%D0%9A%20%D0%A1%D0%9F%D0%95%D0%A6%202026.pdf?cu5uqs) | PARTIAL | Проверенные данные, коммит `c3e6488`. |
| `miccedu-44` | Воронежский государственный технический университет | R | — | [Запрос](https://abiturient.cchgeu.ru/osnovnye-svedeniya-postupayushchim/bak-spec/) | SOURCE BLOCKED | Два таймаута соединения. План головного ВГТУ не получен. |
| `miccedu-287` | Тверской государственный университет | R | Эта ветка | [Оригинал](https://tversu.ru/abitur/bachelor/) | PARTIAL | Проверенные данные, коммит `1b75dbb`. |
| `miccedu-342` | Ярославский государственный университет им. Демидова | R | — | [Запрос](https://www.uniyar.ac.ru/) | SOURCE BLOCKED | Два таймаута соединения. План по направлениям не подтверждён. |
| `miccedu-173` | Новгородский государственный университет | R | `acceptance` | [Review](https://novsu.ru/upload/iblock/86a/ogyreaadw3jznm28r9m4pnkq15una6j5/%D0%9A%D0%BE%D0%BB-%D0%B2%D0%BE%20%D0%BC%D0%B5%D1%81%D1%82%20%D0%BF%D0%BE%20%D1%80%D0%B0%D0%B7%D0%BB%D0%B8%D1%87%D0%BD%D1%8B%D0%BC%20%D1%83%D1%81%D0%BB%D0%BE%D0%B2%D0%B8%D1%8F%D0%BC%20%D0%BF%D1%80%D0%B8%D0%B5%D0%BC%D0%B0_2026.pdf) | ALREADY REVIEWED | 4 review, 71 записей и 241 групп в базе ветки. |
| `miccedu-114` | Курский государственный университет | R | `acceptance` | [Review](https://kursksu.ru/abitur/bachelor/) | PARTIAL | 2 review, 80 записей и 291 групп в базе ветки. Импорт требует подтверждённого verification_status. |
| `miccedu-26` | Брянский государственный университет | R | — | [Запрос](https://brgu.ru/Abitur/bank/2026/doc/bachelor/3.pdf) | SOURCE BLOCKED | Два таймаута соединения на официальном PDF. |
| `miccedu-93` | Калужский государственный университет им. Циолковского | R | — | [Запрос](https://tksu.ru/abitur/priem-2026/bachelor-2026/%D0%91%20-%20%D0%9A%D0%BE%D0%BB%D0%B8%D1%87%D0%B5%D1%81%D1%82%D0%B2%D0%BE%20%D0%BC%D0%B5%D1%81%D1%82%20%D0%B4%D0%BB%D1%8F%20%D0%BF%D1%80%D0%B8%D0%B5%D0%BC%D0%B0%20%D0%BD%D0%B0%20%D0%BE%D0%B1%D1%83%D1%87%D0%B5%D0%BD%D0%B8%D0%B5%20%D0%B2%20%D1%80%D0%B0%D0%BC%D0%BA%D0%B0%D1%85%20%D0%9A%D0%A6%D0%9F%20%D0%BF%D0%BE%20%D1%80%D0%B0%D0%B7%D0%BB%D0%B8%D1%87%D0%BD%D1%8B%D0%BC%20%D1%83%D1%81%D0%BB%D0%BE%D0%B2%D0%B8%D1%8F%D0%BC%20%D0%BF%D0%BE%D1%81%D1%82%D1%83%D0%BF%D0%BB%D0%B5%D0%BD%D0%B8%D1%8F%20%28%D1%81%20%D1%83%D0%BA%D0%B0%D0%B7%D0%B0%D0%BD%D0%B8%D0%B5%D0%BC%20%D0%BA%D0%B2%D0%BE%D1%82%29.pdf) | SOURCE BLOCKED | Два таймаута соединения на официальном PDF по бюджетным местам. |
