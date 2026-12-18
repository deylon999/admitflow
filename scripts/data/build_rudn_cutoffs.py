"""Reproduce the unambiguous rows of RUDN's published budget cutoff table."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/rudn-cutoffs'
DIGEST = 'b4772ff550155aec287ab792c18a719a129d27a30a928d4678999f70de8dc2b7'
URL = 'https://admission.rudn.ru/upload/Prokhodnye_balli_na_byudzhet_RUDN_2022_2026.pdf'
XHTML = '{http://www.w3.org/1999/xhtml}'
SCORE_COLUMNS = (1352, 1598, 1844, 2089, 2335)
COUNT_COLUMNS = (1229, 1475, 1721, 1966, 2212)
YEARS = (2022, 2023, 2024, 2025, 2026)
LEVELS = {'03': ('Бакалавриат', 'bachelor'), '05': ('Специалитет', 'specialist')}


def read_words(body):
    if hashlib.sha256(body).hexdigest() != DIGEST:
        raise ValueError('Original SHA-256 mismatch')
    xml = subprocess.check_output(['pdftotext', '-bbox-layout', '-', '-'], input=body)
    page, = ElementTree.fromstring(xml).iter(f'{XHTML}page')
    return [(float(word.attrib['xMin']), float(word.attrib['yMin']), (word.text or '').strip())
            for word in page.iter(f'{XHTML}word')]


def cell(words, left, right):
    return ' '.join(text for x, _, text in words if left <= x < right)


def number(words, x):
    values = [text for left, _, text in words if abs(left - x) <= 1]
    if values in ([], ['-'], ['–'], ['—']):
        return None
    if len(values) != 1 or not re.fullmatch(r'[0-9]{1,4}', values[0]):
        raise ValueError('Unexpected numeric cell')
    return int(values[0])


def extract(body):
    words = read_words(body)
    for year, count_x, score_x in zip(YEARS, COUNT_COLUMNS, SCORE_COLUMNS, strict=True):
        year_words = sorted(w for w in words if count_x <= w[0] < score_x and 135 < w[1] < 145)
        headers = {(round(x), text) for x, y, text in words if 212 < y < 230}
        if (''.join(w[2] for w in year_words) != str(year)
                or (count_x, 'приёма') not in headers or (score_x, 'балл') not in headers):
            raise ValueError('Campaign headers do not match the published columns')

    anchors = sorted((y, text) for x, y, text in words if 145 < x < 155 and y > 285)
    if len(anchors) != 80 or len(set(y for y, _ in anchors)) != len(anchors):
        raise ValueError('Unexpected number of source rows')
    rows = []
    skipped = Counter()
    for line, (baseline, code) in enumerate(anchors, 1):
        next_y = anchors[line][0] if line < len(anchors) else baseline + 22
        on_line = sorted(w for w in words if abs(w[1] - baseline) < 0.6)
        level = LEVELS.get(code.split('.')[1]) if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code) else None
        form = cell(on_line, 735, 925)
        if not level or cell(on_line, 1080, 1210) != level[0] or form != 'Очная (дневная)':
            skipped['level_or_form'] += 1
            continue
        if cell(on_line, 925, 1080) != 'Общий конкурс':
            skipped['funding'] += 1
            continue
        if any(245 <= x < 735 and baseline - 4 < y < next_y - 4 and abs(y - baseline) >= 0.6
               for x, y, _ in words):
            skipped['wrapped_programme_or_group'] += 1
            continue
        faculty, programme, group = (cell(on_line, lo, hi) for lo, hi in ((0, 140), (245, 485), (485, 735)))
        if not all((faculty, programme, group)):
            skipped['missing_group_details'] += 1
            continue
        for year, count_x, score_x in zip(YEARS, COUNT_COLUMNS, SCORE_COLUMNS, strict=True):
            actual = number(on_line, count_x)
            cutoff = number(on_line, score_x)
            if actual is None or actual <= 0 or cutoff is None or cutoff <= 0:
                skipped['missing_count_or_cutoff'] += 1
                continue
            if (line, year) == (9, 2024):
                skipped['unconfirmed_score_scale'] += 1
                continue
            if any(count_x - 2 <= x < score_x + 80
                   and (abs(y - baseline) >= 0.6 or min(abs(x - count_x), abs(x - score_x)) > 1)
                   and baseline - 4 < y < next_y - 4 for x, y, _ in words):
                skipped['ambiguous_numeric_cell'] += 1
                continue
            rows.append(dict(year=year, programmeCode=code, programme=programme, faculty=faculty,
                             competitionGroup=group, competitionGroupId=None, level=level[1],
                             studyForm='full-time', funding='budget', quota='general',
                             enrolledCount=actual, seats=None, cutoff=cutoff, sourceRow=line))

    counts = Counter(row['year'] for row in rows)
    return dict(universityId='miccedu-222', source=dict(url=URL, sha256=DIGEST),
                records=rows, coverage={str(year): counts[year] for year in YEARS},
                excluded=dict(sorted(skipped.items())), trainingEligibleRows=0,
                limitations=['The PDF does not give a stable competition group ID, seat count or dated release per campaign.',
                             'The contract table is excluded because its terminal rows contain an overlapping budget table.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    output = ROOT / 'cutoffs.json'
    result = extract((ROOT / f'{DIGEST}.pdf').read_bytes())
    data = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if data != output.read_bytes():
            parser.exit(1, 'Published artefact differs from the original\n')
    else:
        output.write_bytes(data)


if __name__ == '__main__':
    main()
