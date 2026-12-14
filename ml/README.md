# ML data

The cutoff reports and enrollment aggregates are versioned here. Before
running their rebuilds, stage the exact cutoff originals from reviewed
PR #61 into ignored paths. The helper validates each file against the SHA-256
in its name. Poppler is required for the PDF builders.

```sh
git fetch --no-tags origin 76c7d4c5e47a14d8857a65614106edd171cfacb6
python scripts/data/stage_kan232_originals.py
for check in hse_cutoffs kbsu_2020 kbsu_2024 kbsu_cutoffs nstu_cutoffs omgpu_cutoffs rudn_cutoffs historical_cutoff_passport; do
    python "scripts/data/build_$check.py" --check
done
```

The historical MICCEDU capture bundle and Adyghe State enrollment originals
are separate inputs. Keep them outside Git and verify their hashes against
the corresponding passports before rebuilding.

## miccedu-admission-history (KAN-232)

**Coverage.** The committed baseline covers monitoring editions 2022–2025 (admission campaigns 2021–2024). The passport reports measured coverage for each edition. Earlier editions still need capture.

`data/miccedu-admission-history.csv` holds historical admission indicators of Russian universities from the official monitoring of higher education (MICCEDU), editions 2016–2025. `data/miccedu-admission-history.passport.json` describes coverage, gaps and bias.

**Grain.** One row per university (head organisation of the 2025 monitoring catalog) and admission year. The monitoring has no competition-group cutoffs, so there are no group-level labels here.

**Columns.**

| Column | Meaning |
| --- | --- |
| `registry_id` | MICCEDU institution id, stable across editions |
| `ogrn`, `departmental` | From the accreditation register match (KAN-217); empty when not matched |
| `region`, `ownership` | Region from the 2025 catalog; ownership `state` / `non_state` / `unknown` from the legal form in the name (an autonomous non-profit organisation is `non_state` even when founded by the state) |
| `edition`, `admission_year` | Monitoring edition E describes the campaign of year E-1 |
| `avg_ege_budget` | Average EGE of students admitted full-time on budget places |
| `avg_ege_budget_excl_special` | Same, excluding special rights and the target quota |
| `avg_ege_paid` | Average EGE of students admitted full-time on paid places |
| `avg_min_ege` | Minimum EGE of admitted students, averaged over the university's programmes. Closest university-level analogue of a passing score; not a group cutoff |
| `olympiad_final_stage`, `olympiad_other`, `target_admitted` | Counts of admitted olympiad winners and target-quota students |
| `source_url`, `page_sha256`, `fetched_at` | Provenance of each row |

An empty cell means no usable published value. A published zero in a score aggregate is treated as missing. Zero in a count remains a count.

**No future leakage.** Data of the campaign of year Y appears in edition Y+1, which is published the following year (edition 2025 with 2024 data was published on 03.02.2026). A model for campaign T may use only `admission_year <= T - 2`: `build_admission_history.training_rows(rows, T)`. For dated validation, pass `as_of` as a timezone-aware prediction timestamp. The captured page must predate that timestamp. Rows with missing or ambiguous capture dates are excluded.

**Rebuild.**

```
python scripts/capture_admission_history.py --editions 2022-2025 --output capture.jsonl.gz --originals originals
python scripts/build_admission_history.py capture.jsonl.gz --originals originals
```

For a byte-for-byte verification, use the historical capture bundle and add `--require-originals --check` to the build command. The raw capture is kept outside Git. Its SHA-256 is in the passport. A fresh capture records new retrieval timestamps and can contain revised source pages. The baseline bundle is named `kan232-monitoring-editions-2022-2025-sources.tar.gz` (SHA-256 `9a14f24a2a3ff973b883a39763b6b871d5f8160fedcde1828c610eef0e499c20`). Use its `kan232-monitoring-editions-2022-2025.jsonl.gz` and `kan232-monitoring-originals` as the build inputs.

To verify a limited batch, run
`python scripts/capture_admission_history.py --editions 2025 --max-pages 20 --pause 2 --output capture.jsonl.gz`.
Repeat with the same output to continue. Network timeouts, HTTP 408, 429 and
5xx remain eligible for the next run. The build reports unavailable pages and
coverage separately from rows with verified indicators. Use `--originals PATH` to
retain exact HTML bytes under their SHA-256 for newly fetched pages. Pass the
same `--originals PATH` to the build command to re-extract tables from retained
files and report how many successful captures have an exact original. The passport
reports recorded pages, parsed tables, and universities with a usable score
separately for each monitoring edition.


## KBSU historical cutoff pilot (KAN-232)

[`data/kbsu-cutoffs/cutoffs.csv`](data/kbsu-cutoffs/cutoffs.csv) contains 430
published cutoff scores for full-time bachelor and specialist admissions at
Kabardino-Balkarian State University in 2021–2023 and 2025. The
[passport](data/kbsu-cutoffs/passport.json) records coverage by year and column.
One published row in 2025 has no cutoff in any column.

Each row records the official source URL, PDF SHA-256, line in the extracted
layout (table row for 2021) and original column. The budget column and the abbreviated 2022 source column «Спец. квота» leave the normalized quota empty.
Competition group IDs, historical rules and point-in-time publication dates
are missing, so the passport records zero training-eligible rows. The
[official archive](https://pk.kbsu.ru/prohodnye-bally-predydushhih-let/) has
other years with different layouts that are outside this pilot.

Install Poppler and run from the repository root:

```sh
python scripts/data/build_kbsu_cutoffs.py --check
```

## ОмГПУ, опубликованные баллы за 2026 год (KAN-232)

[Пилот ОмГПУ](data/omgpu-cutoffs/cutoffs.json) содержит 113 проходных баллов
по 39 строкам профилей бакалавриата для очной и заочной формы. Число
бюджетных мест и баллы относятся к разным колонкам официальной таблицы.
Пропуски в проходных оставлены пустыми. Коды программ, идентификаторы
конкурсов и даты публикации для расчёта на историческую дату отсутствуют.
Паспорт набора фиксирует ноль строк, пригодных для обучения.
[Страница приёмной комиссии](https://omgpu.ru/prohodnye-bally)

```sh
python scripts/data/build_omgpu_cutoffs.py --check
```

## КБГУ, места и баллы за 2020 год (KAN-232)

[Таблица КБГУ за 2020 год](data/kbsu-cutoffs/seats-and-cutoffs-2020.json)
содержит 49 опубликованных строк очного бюджетного приёма. Для каждой
сохранены опубликованные места и диапазоны баллов по КЦП, особой и целевой
квотам, когда соответствующие поля заполнены. Нули мест сохранены как нули.
КЦП с учётом дополнительных мест не пересчитываются в места общего конкурса.

```sh
python scripts/data/build_kbsu_2020.py --check
```

## Сводный паспорт проходных баллов (KAN-232)

[Паспорт](data/historical-cutoff-passport.json) показывает, по каким вузам и
кампаниям собраны официальные проходные баллы. Он фиксирует SHA-256 каждого
артефакта и ограничения источников. Агрегаты мониторинга вузов в этот паспорт
не включены. Сейчас подтверждённых конкурсных групп для обучения нет.

```sh
python scripts/data/build_historical_cutoff_passport.py --check
```

## АГУ, приказ о зачислении № 1875 от 9 августа 2024 года (KAN-232)

[Агрегаты АГУ](data/adyg-enrollment/order-1875-2024.json) содержат места, число
зачисленных и минимальный балл по конкурсной группе в рамках одного приказа.
Более поздние приказы могут изменить итог кампании. HTML с кодами
поступающих хранится вне Git. Проверить агрегаты можно с точным оригиналом:

```sh
python scripts/data/build_adyg_enrollment.py path/to/order-1875.html --check
```

[Приказ № 1967 от 28 августа 2024 года](data/adyg-enrollment/order-1967-2024.json)
охватывает семь групп дополнительного конкурса. Имена групп сохранены с
суффиксом «Доп» из публикации. Агрегаты двух приказов хранятся отдельно.

Приказы от 9 августа 2024 года по [очно-заочной форме](data/adyg-enrollment/order-1876-2024.json)
и [заочной форме](data/adyg-enrollment/order-1877-2024.json) хранятся отдельно
от приказа по очной форме.
