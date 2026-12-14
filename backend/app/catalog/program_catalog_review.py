"""Reviewed programme-document extraction; no applicant rows or implicit contests.

Original bytes must match a versioned review. Extractors preserve the scope of
the official document; aggregate places never become general-competition seats.
"""
from collections import Counter
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.catalog.catalog_identity import campaign_id, competition_group_id
from app.sources.fetcher import MAX_SOURCE_BYTES

REVIEWS = Path(__file__).resolve().parents[1] / 'data' / 'program-catalog-reviews.json'


def clean(value):
    return ' '.join(value.split())


def decode_html(body):
    """Decode an official HTML document using its declared single-byte charset."""
    match = re.search(rb'<meta[^>]+charset=["\']?([A-Za-z0-9_.:-]+)', body[:4096],
                      re.IGNORECASE)
    if match and match.group(1).decode('ascii', 'ignore').lower() in ('windows-1251', 'cp1251'):
        return body.decode('cp1251', errors='strict')
    return body.decode('utf-8', errors='strict')


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _record(key, title, code=None, study_form=None, totals=None):
    return dict(source_key=key, title=title, code=code, study_form=study_form,
                funding=None, category=None, seats=None, admission_totals=totals,
                groups=[])


def hse_announcement(doc, review):
    if review['university_id'] != 'miccedu-1766' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    paragraphs = doc.select('#w-3369 p.lead')
    if len(paragraphs) != 1:
        raise ValueError('catalog_source_structure_changed')
    paragraph = paragraphs[0]
    text = clean(paragraph.get_text(' ', strip=True))
    if not text.startswith(f'В {review["year"]} году') or 'бакалаврские программы' not in text:
        raise ValueError('catalog_campaign_mismatch')
    # Scope ends at the explicit Moscow marker, before branch programmes.
    marker = '(Школа дизайна НИУ ВШЭ — Москва)'
    if text.count(marker) != 1:
        raise ValueError('catalog_university_scope_mismatch')
    moscow = text[:text.index(marker)]
    moscow_links = []
    for child in paragraph.children:
        if marker in clean(child.get_text(' ', strip=True) if hasattr(child, 'get_text') else str(child)):
            break
        if getattr(child, 'name', None) == 'a':
            moscow_links.append(child)
    records = []
    for selection in review['selection']:
        path = selection['source_key']
        links = [a for a in paragraph.select('a[href]') if urlsplit(a['href']).hostname == 'design.hse.ru' and urlsplit(a['href']).path == path]
        if len(links) != 1:
            raise ValueError('catalog_program_identity_ambiguous')
        literal = clean(links[0].get_text(' ', strip=True))
        if links[0] not in moscow_links or literal not in moscow:
            raise ValueError('catalog_university_scope_mismatch')
        title = literal.removeprefix('«').removesuffix('»')
        records.append(_record(path, title))
    return records


def sgu_admission_plan(doc, review):
    if review['university_id'] != 'sgu-saratov' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    year = review['year']
    links = [a for a in doc.select('a[href]') if a.get('href') == review['url']]
    scoped = False
    for link in links:
        menu = link.find_parent('li', class_='burger-menu__wrap-sub-disclosure')
        label = menu.select_one('a.burger-menu__sub-disclosure') if menu else None
        if label and clean(label.get_text(' ', strip=True)) == f'Приём {year}':
            scoped = True
    if not scoped:
        raise ValueError('catalog_campaign_mismatch')
    tables = [t for t in doc.select('table') if review['selection'][0]['source_key'] in t.get_text()]
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    subtitle = table.find_previous('div', class_='subtitle')
    heading = table.find_previous('h2')
    if (not subtitle or clean(subtitle.get_text(' ', strip=True)) != 'СГУ (головной вуз) Бакалавриат'
            or not heading or 'по очной форме обучения' not in clean(heading.get_text(' ', strip=True))):
        raise ValueError('catalog_university_scope_mismatch')
    headers = table.select('tr')[0].find_all('th', recursive=False)
    if (len(headers) != 8 or '(общее число мест)' not in clean(headers[2].get_text(' ', strip=True))
            or f'15.04.{year}' not in headers[3].get_text() or 'Отдельная квота' not in headers[5].get_text()
            or 'платных' not in headers[6].get_text()):
        raise ValueError('catalog_source_structure_changed')
    records = []
    def number(cell):
        value = clean(cell.get_text(' ', strip=True))
        if not value or value in ('—', '–', '-'):
            return None
        if not re.fullmatch(r'\d{1,7}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)
    for selection in review['selection']:
        code = selection['source_key']
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            raise ValueError('catalog_invalid_program_code')
        cells = [n for n in table.select('.direction-name') if clean(n.get_text(' ', strip=True)).startswith(code + ' ')]
        if len(cells) != 1:
            raise ValueError('catalog_program_identity_ambiguous')
        title = clean(cells[0].get_text(' ', strip=True))[len(code)+1:]
        row = cells[0].find_parent('tr').find_all('td', recursive=False)
        if len(row) != 8:
            raise ValueError('catalog_source_structure_changed')
        totals = dict(budget_total=number(row[2]), target_quota=number(row[3]),
                      special_quota=number(row[4]), separate_quota=number(row[5]), paid_total=number(row[6]))
        records.append(_record(code, title, code, 'full-time', totals))
    return records


def hse_urban_announcement(doc, review):
    if review['university_id'] != 'miccedu-1766' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    year = review['year']
    headings = [clean(node.get_text(' ', strip=True)) for node in doc.select('.post__text h4.block-title')]
    if headings.count(f'5. Как поступить в бакалавриат в {year} году?') != 1:
        raise ValueError('catalog_campaign_mismatch')
    key = '/ba/up/'
    title = 'Девелопмент и городское планирование'
    links = doc.select('.post__text p a[href="https://www.hse.ru/ba/up/"]')
    lead = [link for link in links
            if clean(link.get_text(' ', strip=True)) == f'«{title}»'
            and f'от поступления в {year} году' in clean(link.parent.get_text(' ', strip=True))]
    titles = doc.select('.post__content h1.post-title')
    if (len(lead) != 1 or len(titles) != 1
            or not clean(titles[0].get_text(' ', strip=True)).startswith(f'Бакалавриат «{title}»:')
            or [selection['source_key'] for selection in review['selection']] != [key]):
        raise ValueError('catalog_source_structure_changed')
    return [_record(key, title)]


EXTRACTORS = {'hse-moscow-announcement-v1': hse_announcement, 'sgu-head-full-time-plan-v1': sgu_admission_plan,
              'hse-urban-announcement-v1': hse_urban_announcement}


def nntu_department_brochure(body, review):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-169' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
        if pdf.is_encrypted or len(pdf.pages) != 2:
            raise ValueError('catalog_source_structure_changed')
        cover, admission = (clean(page.extract_text()) for page in pdf.pages)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if ('Нижегородский государственный технический университет им. Р.Е. Алексеева' not in cover
            or 'Металлургические технологии и оборудование' not in cover):
        raise ValueError('catalog_university_scope_mismatch')
    heading = f'В {review["year"]} году проводится приём для ОЧНОГО обучения по следующим образовательным программам:'
    if admission.count(heading) != 1:
        raise ValueError('catalog_campaign_mismatch')
    contents = admission.split(heading, 1)[1].strip()
    match = re.match(r'Бакалавриат ([0-9]{2}\.03\.[0-9]{2}) «Металлургия» Профиль «([^»]+)»', contents)
    if not match or len(re.findall(r'Бакалавриат [0-9]{2}\.03\.[0-9]{2}', contents)) != 1:
        raise ValueError('catalog_source_structure_changed')
    code, profile = match.groups()
    key = f'{code}:{profile}'
    if [s['source_key'] for s in review['selection']] != [key]:
        raise ValueError('catalog_program_identity_ambiguous')
    return [_record(key, profile, code, 'full-time')]


HSE_2026_FORMS = {'очная форма обучения': 'full-time', 'очно-заочная форма обучения': 'part-time',
                  'заочная форма обучения': 'extramural'}
HSE_2026_HEADER = re.compile(
    r'^(?:НАПРАВЛЕНИЕ ПОДГОТОВКИ|СПЕЦИАЛЬНОСТЬ|Направление подготовки|Специальность)\s+'
    r'(\d{2}\.\d{2}\.\d{2})\s+(.+)$', re.I)
HSE_2026_NUMBER = re.compile(r'^(\d{1,7})(?:\s+(\d{1,3}))?\*?$')


def hse_seat_plan(doc, review):
    """HSE's official 2026 bachelor/specialist seat plan, one row per programme and form.

    The published table has one budget total plus explicit special-right,
    target, separate-quota, paid and foreign-paid columns. Aggregate budget is
    never relabelled as a general-competition group; only explicit columns
    become groups.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-1766' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    title_text = clean(doc.title.get_text(' ', strip=True)) if doc.title else ''
    if f'в {review["year"]} году' not in title_text or 'Количество бюджетных и платных мест' not in title_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    headers = table.find('tr').find_all(['th', 'td'], recursive=False)
    header_text = [clean(cell.get_text(' ', strip=True)) for cell in headers]
    if (len(headers) != 8 or 'Бюджетные' not in header_text[2] or 'платных' not in header_text[6]
            or 'иностранных' not in header_text[7]):
        raise ValueError('catalog_source_structure_changed')

    def number(cell):
        value = clean(cell.get_text(' ', strip=True))
        if value in ('', '-', '—', '–'):
            return None
        match = HSE_2026_NUMBER.fullmatch(value)
        if not match:
            raise ValueError('catalog_invalid_places')
        return int(match.group(1))

    form = code = programme = None
    records = []
    for row in table.find_all('tr')[1:]:
        cells = row.find_all(['th', 'td'], recursive=False)
        if len(cells) == 1:
            value = clean(cells[0].get_text(' ', strip=True))
            if value in HSE_2026_FORMS:
                form, code, programme = HSE_2026_FORMS[value], None, None
                continue
            match = HSE_2026_HEADER.match(value)
            if match:
                code, programme = match.group(1), match.group(2).strip()
                continue
            if value.startswith('Итого') or value == 'Всего:':
                continue
            raise ValueError('catalog_source_structure_changed')
        if len(cells) != 8 or form is None or code is None or programme is None:
            raise ValueError('catalog_source_structure_changed')
        name = clean(cells[0].get_text(' ', strip=True))
        if name.startswith('Итого') or name == 'Всего:':
            continue
        if code.split('.')[1] != levels[review['level']]:
            continue
        key = f'{code}:{name}'
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=number(cells[2]), special_quota=number(cells[3]),
                      target_quota=number(cells[4]), separate_quota=number(cells[5]),
                      paid_total=number(cells[6]), paid_foreign=number(cells[7]),
                      online=clean(cells[1].get_text(' ', strip=True)) == 'Да')
        record = _record(key, name, code, form, totals)
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        for category, label, funding, seats in (
                ('special-right', 'особое право', 'budget', totals['special_quota']),
                ('target-quota', 'целевая квота', 'budget', totals['target_quota']),
                ('separate-quota', 'отдельная квота', 'budget', totals['separate_quota']),
                ('general', 'платные места', 'paid', totals['paid_total']),
                ('foreign-paid', 'иностранные граждане, платные места', 'paid', totals['paid_foreign'])):
            if seats is None:
                continue
            # The programme title can exceed the group ID limit; hash it into a
            # stable, reproducible discriminator instead of truncating names.
            token = hashlib.sha256(name.encode('utf-8')).hexdigest()[:16]
            official_id = f'{code}:{form}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{name} · {label}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['hse-seat-plan-2026-v1'] = hse_seat_plan


RUDN_2026_FORMS = {'Очная (дневная)': 'full-time', 'Очно-заочная (вечерняя)': 'part-time', 'Заочная': 'extramural'}
RUDN_2026_SEATS = {'бюджетные места': 'budget_total', 'платные места': 'paid_total',
                   'Особая квота': 'special_quota', 'Отдельная квота': 'separate_quota',
                   'Целевая квота': 'target_quota',
                   'Совмещенная квота (отдельная, целевая)': 'combined_quota'}


def rudn_directions_2026(doc, review):
    """RUDN's 2026 bachelor/specialist direction page, one reviewed row per programme.

    The page duplicates some rows without a distinguishing official attribute;
    those keys stay unconfirmed and are excluded instead of being merged. Branch
    faculties are excluded from the head organisation.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-222' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    if not doc.select(f'a[href*="/pk/examprogs/{review["year"]}/"]'):
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for block in doc.select('div.program_top_line_inner'):
        accordeon = block.find_parent('div', class_='accordeon_search_item')
        if accordeon is None:
            continue
        direction = accordeon.select_one('.accordeon_header .title')
        match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$', clean(direction.get_text(' ', strip=True)) if direction else '')
        if not match:
            continue
        code, direction_title = match.groups()
        if code.split('.')[1] != levels[review['level']]:
            continue
        faculty = block.find_parent('div', class_='sub_accordeon_item')
        faculty_header = faculty.select_one('.sub_accordeon_header .title') if faculty else None
        faculty_text = clean(faculty_header.get_text(' ', strip=True)) if faculty_header else ''
        if 'филиал' in faculty_text.casefold():
            continue
        area = block.find_parent('div', class_='sub_accordeon_area')
        type_id = area.get('data-type') if area else None
        type_item = accordeon.select_one(f'.type_item[data-type="{type_id}"]') if type_id else None
        form_text = clean(type_item.get_text(' ', strip=True)) if type_item else ''
        form = RUDN_2026_FORMS.get(form_text)
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        data_id = block.get('data-id')
        select = accordeon.select_one(f'.program_select_item_data[data-id="{data_id}"]') if data_id else None
        title_node = select.select_one('.title') if select else block.select_one('.program_top_line .program_header')
        lang_node = select.select_one('.lang_title') if select else block.select_one('.lang_type')
        programme = clean(title_node.get_text(' ', strip=True)) if title_node else direction_title
        language = clean(lang_node.get_text(' ', strip=True)) if lang_node else ''
        seats = {}
        for item in block.select('.filter-drawer-info .drawer-info'):
            label = item.select_one('.filter-small-title')
            value = item.select_one('.filter-big-text')
            if not label or not value:
                continue
            key = RUDN_2026_SEATS.get(clean(label.get_text(' ', strip=True)))
            text = clean(value.get_text(' ', strip=True)).removesuffix('*')
            if key is None or text in ('', '-', '—', '–'):
                continue
            if not re.fullmatch(r'\d{1,7}', text):
                raise ValueError('catalog_invalid_places')
            seats[key] = int(text)
        key = f'{code}:{programme}:{language}:{form}'
        totals = {name: seats.get(name) for name in
                  ('budget_total', 'paid_total', 'special_quota', 'separate_quota', 'target_quota', 'combined_quota')}
        record = _record(key, programme, code, form, totals)
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        for category, label, funding, seat_key in (
                ('special-quota', 'особая квота', 'budget', 'special_quota'),
                ('separate-quota', 'отдельная квота', 'budget', 'separate_quota'),
                ('target-quota', 'целевая квота', 'budget', 'target_quota'),
                ('combined-quota', 'совмещенная квота (отдельная, целевая)', 'budget', 'combined_quota'),
                ('general', 'платные места', 'paid', 'paid_total')):
            count = totals[seat_key]
            if count is None:
                continue
            token = hashlib.sha256(f'{programme}:{language}'.encode('utf-8')).hexdigest()[:16]
            official_id = f'{code}:{form}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{programme} · {label}', study_form=form,
                funding=funding, category=category, seats=count))
        records.append(record)
    counts = Counter(record['source_key'] for record in records)
    records = [record for record in records if counts[record['source_key']] == 1]
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['rudn-directions-2026-v1'] = rudn_directions_2026


def itmo_programs_2026(doc, review):
    """ITMO's official 2026-2027 bachelor programme list.

    The list confirms programme titles and codes only. It does not publish
    study form, funding or seats; those stay null and no competition group is
    invented. The list is linked from the 2026-2027 bachelor admission page.
    """
    if review['university_id'] != 'miccedu-234' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Образовательные программы' not in text or 'бакалавриат' not in text.casefold():
        raise ValueError('catalog_source_structure_changed')
    cards = doc.select('div.ProgramsList_card__NdCoF')
    if not 5 <= len(cards) <= 60:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for card in cards:
        title_node = card.select_one('h5')
        code_node = card.select_one('p')
        if not title_node or not code_node:
            raise ValueError('catalog_source_structure_changed')
        title = clean(title_node.get_text(' ', strip=True))
        match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$', clean(code_node.get_text(' ', strip=True)))
        if not match:
            raise ValueError('catalog_source_structure_changed')
        code = match.group(1)
        key = f'{code}:{title}'
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, code)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['itmo-programs-2026-v1'] = itmo_programs_2026


ITMO_SEAT_LABELS = {'бюджетных': 'budget_total', 'контрактных': 'paid_total',
                    'целевая': 'target_quota', 'особая': 'special_quota',
                    'отдельная': 'separate_quota'}
ITMO_SEAT_FORMS = {'Очная': 'full-time', 'Очно-заочная': 'part-time', 'Заочная': 'extramural'}


def itmo_program_seat_2026(doc, review):
    """ITMO programme page: first seat table matching the official list card.

    The page may contain related programme cards. The review carries the
    official list title/code and the extractor uses only the first seat table
    whose nearby code matches that card; no table means null seats, never zero.
    """
    if review['university_id'] != 'miccedu-234' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    title = clean(review['program_title'])
    code = review['program_code']
    if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code) or not title:
        raise ValueError('catalog_invalid_program_code')
    items = []
    for element in doc.select('div.t396__elem[data-elem-type="text"]'):
        top, left = element.get('data-field-top-value'), element.get('data-field-left-value')
        atom = element.select_one('.tn-atom')
        if atom and top is not None and left is not None:
            try:
                items.append((int(float(top)), int(float(left)), atom.get_text(' ', strip=True)))
            except ValueError:
                pass
    label_items = [(top, left, text) for top, left, text in items if text in ITMO_SEAT_LABELS]
    chosen = None
    for band_top in sorted({top for top, _, text in label_items if text == 'бюджетных'}):
        nearby_codes = [(abs(top - band_top), text) for top, left, text in items
                        if left <= 100 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', text)
                        and abs(top - band_top) <= 50]
        if nearby_codes and min(nearby_codes)[1] != code:
            continue
        chosen = band_top
        break
    seats = {}
    form = None
    if chosen is not None:
        for top, left, text in label_items:
            if abs(top - chosen) > 3:
                continue
            values = [(abs(value_top - top), value_top, value_left, value)
                      for value_top, value_left, value in items
                      if abs(value_left - left) <= 5 and re.fullmatch(r'\d{1,5}', value)
                      and 0 < top - value_top <= 60]
            if values:
                values.sort()
                seats[ITMO_SEAT_LABELS[text]] = int(values[0][3])
        forms = [(abs(top - chosen), text) for top, left, text in items
                 if left <= 100 and text in ITMO_SEAT_FORMS and 0 < chosen - top <= 60]
        form = ITMO_SEAT_FORMS[min(forms)[1]] if forms else None
    totals = {key: seats.get(key) for key in
              ('budget_total', 'paid_total', 'special_quota', 'separate_quota', 'target_quota')}
    record = _record(f'{code}:{title}', title, code, form,
                     totals if chosen is not None else None)
    budget, paid = totals['budget_total'], totals['paid_total']
    record['funding'] = 'budget' if budget else 'paid' if paid else None
    record['seats'] = budget if budget else paid if paid else None
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    if form is not None:
        for category, label, funding, key in (
                ('special-quota', 'особая квота', 'budget', 'special_quota'),
                ('target-quota', 'целевая квота', 'budget', 'target_quota'),
                ('separate-quota', 'отдельная квота', 'budget', 'separate_quota'),
                ('general', 'платные места', 'paid', 'paid_total')):
            count = totals[key]
            if not count:
                continue
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            official_id = f'{code}:{form}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=form,
                funding=funding, category=category, seats=count))
    return [record]


EXTRACTORS['itmo-program-seat-2026-v1'] = itmo_program_seat_2026


def nntu_places_2026(doc, review):
    """NNTU's official 2026 KCP bachelor/specialist place tables.

    Only the head-university KCP tables are used; branch tables are skipped.
    KCP is a budget total without a quota breakdown, so it stays a programme
    seat total and no competition group or paid seat is invented.
    """
    if review['university_id'] != 'miccedu-169' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Контрольные цифры приема на 2026 год' not in text or 'НГТУ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for table in doc.find_all('table'):
        context = ' '.join(clean(item.get_text(' ', strip=True))
                           for item in table.find_all_previous(['h1', 'h2', 'h3', 'h4', 'p'], limit=8))
        if review['level'] == 'bachelor' and 'бакалавриата в НГТУ' not in context:
            continue
        if review['level'] == 'specialist' and 'специалитета НГТУ' not in context:
            continue
        for row in table.find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if len(cells) < 3 or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0]):
                continue
            code, title = cells[0], cells[1]
            if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
                continue
            if review['level'] == 'bachelor':
                for form, value in (('full-time', cells[2]), ('part-time', cells[3] if len(cells) > 3 else '')):
                    if not value or not re.fullmatch(r'\d{1,5}', value):
                        continue
                    key = f'{code}:{title}:{form}'
                    if any(record['source_key'] == key for record in records):
                        raise ValueError('catalog_program_identity_ambiguous')
                    record = _record(key, title, code, form, dict(budget_total=int(value)))
                    record['funding'], record['seats'] = 'budget', int(value)
                    records.append(record)
            else:
                if not re.fullmatch(r'\d{1,5}', cells[2]):
                    continue
                key = f'{code}:{title}'
                if any(record['source_key'] == key for record in records):
                    raise ValueError('catalog_program_identity_ambiguous')
                record = _record(key, title, code, None, dict(budget_total=int(cells[2])))
                record['funding'], record['seats'] = 'budget', int(cells[2])
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['nntu-places-2026-v1'] = nntu_places_2026


NSU_PROGRAMME = re.compile(
    r'^(.+?)\s*\((\d{2}\.\d{2}\.\d{2}),\s*(бакалавр|специалист)\)\s*(.*)$')


def nsu_places_2026(doc, review):
    """NSU's official 2026-2027 first-year budget and paid place tables.

    The budget table publishes a total with the separate, special-rights and
    target quotas; the paid table publishes a total. Both are merged into one
    record per published programme identity. Enlarged-group rows (``xx.xx.00``)
    and programme rows whose total is aggregated above them stay excluded rather
    than receiving a copied or invented seat count. Study form is only set when
    the table states it (the part-time paid Psychology row).
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-174' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Бюджетные места' not in text or 'Платные места' not in text or '2026' not in text or 'НГУ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])

    def identity(title, code, form):
        return (code, title, form)

    def add_group(record, title, code, form, category, label, funding, seats):
        token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
        official_id = f'{code}:{form or "unstated"}:{category}:{token}'
        record['groups'].append(dict(
            id=competition_group_id(campaign, review['source_namespace'], official_id,
                                    study_form=form, funding=funding, category=category),
            official_id=official_id, title=f'{title} · {label}', study_form=form,
            funding=funding, category=category, seats=seats))

    records = {}
    for table in tables:
        header = clean(' '.join(cell.get_text(' ', strip=True) for cell in table.find_all('th')))
        is_budget = 'отдельная квота' in header and 'целевое обучение' in header
        is_paid = 'Количество мест' in header and not is_budget
        if not is_budget and not is_paid:
            raise ValueError('catalog_source_structure_changed')
        for row in table.find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if not cells or cells[0] in ('Направления подготовки', 'Итого'):
                continue
            match = NSU_PROGRAMME.match(cells[0])
            if not match:
                continue
            title, code, level_word, rest = match.groups()
            if code.split('.')[1] != levels[review['level']]:
                continue
            if code.endswith('.00') or re.search(r'\d{2}\.\d{2}\.\d{2}', rest):
                continue
            title = clean(title)
            if level_word == 'бакалавр' and code.split('.')[1] != '03':
                raise ValueError('catalog_source_structure_changed')
            if level_word == 'специалист' and code.split('.')[1] != '05':
                raise ValueError('catalog_source_structure_changed')
            form = 'part-time' if 'очно-заочная' in rest else None
            if 'англоязычная' in rest:
                title = clean(f'{title} {rest}')
            if is_budget:
                if len(cells) < 5 or not re.fullmatch(r'\d{1,5}', cells[1]):
                    continue
                totals = dict(
                    budget_total=int(cells[1]),
                    separate_quota=int(cells[2]) if re.fullmatch(r'\d{1,5}', cells[2]) else None,
                    special_quota=int(cells[3]) if re.fullmatch(r'\d{1,5}', cells[3]) else None,
                    target_quota=int(cells[4]) if re.fullmatch(r'\d{1,5}', cells[4]) else None)
                record = _record(f'{code}:{title}:{form}', title, code, form, totals)
                record['funding'], record['seats'] = 'budget', totals['budget_total']
                for category, label, key in (
                        ('separate-quota', 'отдельная квота', 'separate_quota'),
                        ('special-quota', 'особая квота', 'special_quota'),
                        ('target-quota', 'целевая квота', 'target_quota')):
                    count = totals[key]
                    if count is None or form is None:
                        continue
                    add_group(record, title, code, form, category, label, 'budget', count)
                identity_key = identity(title, code, form)
                if identity_key in records:
                    raise ValueError('catalog_program_identity_ambiguous')
                records[identity_key] = record
            else:
                if len(cells) < 2 or not re.fullmatch(r'\d{1,5}', cells[1]):
                    continue
                seats = int(cells[1])
                identity_key = identity(title, code, form)
                record = records.get(identity_key)
                if record is None:
                    record = _record(f'{code}:{title}:{form}', title, code, form, dict(paid_total=seats))
                    record['funding'], record['seats'] = 'paid', seats
                    records[identity_key] = record
                else:
                    totals = record['admission_totals'] or {}
                    if totals.get('paid_total') is not None:
                        raise ValueError('catalog_program_identity_ambiguous')
                    totals['paid_total'] = seats
                    record['admission_totals'] = totals
                if form is not None:
                    add_group(record, title, code, form, 'general', 'платные места', 'paid', seats)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return list(records.values())


EXTRACTORS['nsu-places-2026-v1'] = nsu_places_2026


ISU_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time', 'заочная': 'extramural'}


def isu_places_2026(doc, review):
    """ISU's official 2026 bachelor/specialist plan table.

    Each row publishes the study form, the total budget places, the main budget
    places (general competition), the three quota columns and paid places. The
    total equals the main budget places plus the three quotas; a mismatch is a
    source-structure error, not a silent adjustment. The main budget and quota
    columns become competition groups; explicit zero columns stay in
    admission_totals and do not create empty groups.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-83' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество бюджетных и платных мест' not in text or '2026' not in text or 'Иркутский государственный университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for row in tables[0].find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) not in (9, 10):
            continue
        if len(cells) == 10:
            code, name, language, form_text = cells[:4]
            values = cells[4:]
        else:
            code, name, form_text = cells[:3]
            language, values = None, cells[3:]
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code) or code.split('.')[1] != levels[review['level']]:
            continue
        numbers = []
        for value in values:
            raw = value.replace('*', '').strip()
            if not re.fullmatch(r'\d{1,5}', raw):
                raise ValueError('catalog_source_structure_changed')
            numbers.append(int(raw))
        if len(numbers) != 6:
            raise ValueError('catalog_source_structure_changed')
        total, main, special, separate, target, paid = numbers
        if total != main + special + separate + target:
            raise ValueError('catalog_source_structure_changed')
        form = ISU_FORMS.get(form_text.casefold())
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        title = clean(f'{name} ({language})' if language else name)
        key = f'{code}:{title}:{form}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        if total > 0:
            record['funding'], record['seats'] = 'budget', total
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['isu-places-2026-v1'] = isu_places_2026


MARI_FORMS = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}


def mari_places_2026(doc, review):
    """Mari State University's official 2026 bachelor/specialist plan.

    The plan publishes, per form, the budget total and the special-rights,
    target and separate quotas, plus paid places. The budget total includes the
    quotas, so the main budget places are the exact remainder. The title cell
    can span several form rows; a continuation row without a code reuses the
    previous programme identity. Paid cells may carry a condition after the
    number; the published count is the leading integer.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-124' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'План приема 2026' not in text or '2026-2027' not in text or 'Марийский государственный университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:3]
                                 for cell in row.find_all(['th', 'td'])))
        context = clean(' '.join(cell.get_text(' ', strip=True) for cell in
                                 table.find_all_previous(['p', 'h1', 'h2', 'h3'], limit=3)))
        if ('План приема 2026' in header and 'Бюджетные места' in header
                and 'бакалавриат' in context.casefold() and 'специалитет' in context.casefold()
                and 'магистратура' not in context.casefold()):
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    last = None
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) == 7 and re.match(r'^\d{2}\.\d{2}\.\d{2}\b', cells[0]):
            code, title = cells[0].split(' ', 1)
            form_text, values = cells[1], cells[2:]
        elif len(cells) == 6 and re.match(r'^(Очная|Заочная|Очно-заочная)\b', cells[0], re.I):
            if last is None:
                raise ValueError('catalog_source_structure_changed')
            code, title = last
            form_text, values = cells[0], cells[1:]
        else:
            continue
        if code.split('.')[1] != levels[review['level']]:
            last = (code, title)
            continue
        form = MARI_FORMS.get(form_text.split(',')[0].strip().split()[0].casefold())
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        numbers = []
        for value in values[:4]:
            if not re.fullmatch(r'\d{1,5}', value):
                raise ValueError('catalog_source_structure_changed')
            numbers.append(int(value))
        paid_match = re.match(r'^(\d{1,5})', values[4].replace(' ', ''))
        if not paid_match:
            raise ValueError('catalog_source_structure_changed')
        total, special, target, separate = numbers
        paid = int(paid_match.group(1))
        main = total - special - target - separate
        if main < 0:
            raise ValueError('catalog_source_structure_changed')
        title = clean(title)
        key = f'{code}:{title}:{form}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        if total > 0:
            record['funding'], record['seats'] = 'budget', total
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
        last = (code, title)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['mari-places-2026-v1'] = mari_places_2026


NARFU_FORMS = {'ОФО': 'full-time', 'ЗФО': 'extramural', 'ОЗФО': 'part-time'}


def narfu_places_2026(doc, review):
    """NARFU's official 2026 bachelor/specialist place table.

    Each aggregate row publishes the budget total, separate, special and target
    quotas, main budget places, paid places and grand total. The target cell can
    be a dash while the immediately following profile rows publish the target
    counts; their exact sum must equal the row's unaccounted remainder before it
    is used. A duplicate code/title/form is disambiguated by the published
    campus, not silently dropped.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-1544' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест для приема' not in text or '2026' not in text or 'Северный (Арктический) федеральный университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    parsed = []
    for row in tables[0].find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) != 10 or not re.match(r'^\d{2}\.\d{2}\.\d{2}\b', cells[0]):
            continue
        code, title = cells[0].split(' ', 1)
        form = NARFU_FORMS.get(cells[1])
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        numbers = []
        for value in cells[2:8]:
            raw = value.strip()
            if raw in ('-', '—', '–', ''):
                numbers.append(0)
            elif re.fullmatch(r'\d{1,5}', raw):
                numbers.append(int(raw))
            else:
                raise ValueError('catalog_source_structure_changed')
        parsed.append(dict(code=code, title=clean(title), form=form, numbers=numbers,
                           has_budget=bool(re.fullmatch(r'\d{1,5}', cells[2].strip())),
                           grand=cells[8], campus=cells[9]))
    records = []
    for position, item in enumerate(parsed):
        if not item['has_budget'] or item['code'].endswith('.00'):
            continue
        if item['code'].split('.')[1] != levels[review['level']]:
            continue
        total, separate, special, target, main, paid = item['numbers']
        local_target = 0
        for following in parsed[position + 1:]:
            if following['has_budget'] or following['code'] != item['code'] or following['form'] != item['form']:
                break
            local_target += following['numbers'][3]
        gap = total - (separate + special + target + main)
        if gap != local_target:
            raise ValueError('catalog_source_structure_changed')
        target = gap
        if total + paid != int(item['grand']):
            raise ValueError('catalog_source_structure_changed')
        key = f'{item["code"]}:{item["title"]}:{item["form"]}'
        if len(item['title']) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        records.append(dict(code=item['code'], title=item['title'], form=item['form'], campus=item['campus'],
                            totals=dict(budget_total=total, paid_total=paid, special_quota=special,
                                        separate_quota=separate, target_quota=target),
                            main=main))
    counts = Counter(f'{r["code"]}:{r["title"]}:{r["form"]}' for r in records)
    output = []
    for item in records:
        title = item['title']
        if counts[f'{item["code"]}:{title}:{item["form"]}'] > 1:
            title = clean(f'{title} (кампус: {item["campus"]})')
        key = f'{item["code"]}:{title}:{item["form"]}'
        if len(title) > 300 or len(key) > 300 or any(record['source_key'] == key for record in output):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, item['code'], item['form'], item['totals'])
        if item['totals']['budget_total'] > 0:
            record['funding'], record['seats'] = 'budget', item['totals']['budget_total']
        elif item['totals']['paid_total'] > 0:
            record['funding'], record['seats'] = 'paid', item['totals']['paid_total']
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(f'{title}:{item["form"]}'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', item['main']),
                ('special-quota', 'особая квота', 'budget', item['totals']['special_quota']),
                ('separate-quota', 'отдельная квота', 'budget', item['totals']['separate_quota']),
                ('target-quota', 'целевая квота', 'budget', item['totals']['target_quota']),
                ('general', 'платные места', 'paid', item['totals']['paid_total'])):
            if seats == 0:
                continue
            official_id = f'{item["code"]}:{item["form"]}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=item['form'], funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=item['form'],
                funding=funding, category=category, seats=seats))
        output.append(record)
    if not output:
        raise ValueError('catalog_incomplete_document')
    return output


EXTRACTORS['narfu-places-2026-v1'] = narfu_places_2026


KEMSU_FORMS = ('full-time', 'extramural', 'part-time')


def kemsu_places_2026(doc, review):
    """KemSU's official 2026 bachelor/specialist place table.

    The main table publishes the total and, for each study form, the special
    quota, general budget places and paid places. The total must equal the sum
    of all nine columns; the target-specific table is not merged because it
    publishes a different breakdown. Only non-zero columns become groups.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-99' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'Кемеровский государственный университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:3]
                                 for cell in row.find_all(['th', 'td'])))
        if 'Контрольные цифры приема' in header and 'По договорам' in header:
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) != 12 or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0]):
            continue
        code, title = cells[0], cells[1]
        if code.split('.')[1] != levels[review['level']]:
            continue
        numbers = []
        for value in cells[2:12]:
            if not re.fullmatch(r'\d{1,5}', value):
                raise ValueError('catalog_source_structure_changed')
            numbers.append(int(value))
        total, values = numbers[0], numbers[1:]
        if total != sum(values):
            raise ValueError('catalog_source_structure_changed')
        key_base = f'{code}:{title}'
        if len(title) > 300 or len(key_base) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        token = hashlib.sha256(key_base.encode('utf-8')).hexdigest()[:16]
        for index, form in enumerate(KEMSU_FORMS):
            special, general, paid = values[index], values[3 + index], values[6 + index]
            if special + general + paid == 0:
                continue
            key = f'{key_base}:{form}'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=special + general, paid_total=paid,
                          special_quota=special, separate_quota=None, target_quota=None)
            record = _record(key, title, code, form, totals)
            if totals['budget_total'] > 0:
                record['funding'], record['seats'] = 'budget', totals['budget_total']
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            for category, label, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['kemsu-places-2026-v1'] = kemsu_places_2026


UDSU_FORMS = {'Очная форма обучения': 'full-time', 'Очно-заочная форма обучения': 'part-time',
              'Заочная форма обучения': 'extramural'}


def udsu_places_2026(doc, review):
    """UDSU's official 2026 bachelor/specialist budget place table.

    The table publishes budget totals, target, special, separate and main budget
    places; paid places are not part of this document. A blank-code continuation
    row adds its target places to the preceding programme. Only non-zero columns
    become groups.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-303' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'Удмуртский государственный университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:6]
                                 for cell in row.find_all(['th', 'td'])))
        if 'Общее количество мест' in header and 'Основные бюджетные места' in header:
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    main_by_key = {}
    form = None
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) == 1:
            if cells[0] in UDSU_FORMS:
                form = UDSU_FORMS[cells[0]]
            continue
        if len(cells) != 9:
            continue
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0]):
            if records and re.fullmatch(r'\d{1,5}', cells[4]):
                records[-1]['admission_totals']['target_quota'] += int(cells[4])
            continue
        code, direction, profile = cells[0], cells[1], cells[2]
        if code.split('.')[1] != levels[review['level']]:
            continue
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        numbers = []
        for value in (cells[3], cells[4], cells[6], cells[7], cells[8]):
            numbers.append(int(value) if re.fullmatch(r'\d{1,5}', value) else 0)
        total, target, special, separate, main = numbers
        title = clean(f'{direction} ({profile})' if profile else direction)
        key = f'{code}:{title}:{form}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, target_quota=target, special_quota=special,
                      separate_quota=separate)
        record = _record(key, title, code, form, totals)
        record['funding'], record['seats'] = 'budget', total
        main_by_key[key] = main
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    for record in records:
        totals = record['admission_totals']
        main = main_by_key[record['source_key']]
        if totals['budget_total'] != totals['target_quota'] + totals['special_quota'] + totals['separate_quota'] + main:
            raise ValueError('catalog_source_structure_changed')
        title, code, form = record['title'], record['code'], record['study_form']
        token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
        for category, label, seats in (
                ('general', 'основные бюджетные места', main),
                ('special-quota', 'особая квота', totals['special_quota']),
                ('separate-quota', 'отдельная квота', totals['separate_quota']),
                ('target-quota', 'целевая квота', totals['target_quota'])):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:budget:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding='budget', category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=form,
                funding='budget', category=category, seats=seats))
    return records


EXTRACTORS['udsu-places-2026-v1'] = udsu_places_2026


GUAP_PROGRAMME = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$')


def guap_places_2026(doc, review):
    """GUAP's official 2026 full-time bachelor/specialist place tables.

    Each row publishes budget, paid, special, separate and target places; the
    main budget places are the exact remainder. The two tables are the bachelor
    and specialist plans. One row whose combined profile title exceeds the
    shipped 300-character limit is left unconfirmed.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'guap-spb' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Контрольные цифры приема' not in text or '2026' not in text or 'ГУАП' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = [table for table in doc.find_all('table')
              if 'Контрольные цифры приема' in clean(' '.join(
                  cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                  for cell in row.find_all(['th', 'td'])))
              and 'Платные места' in clean(' '.join(
                  cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                  for cell in row.find_all(['th', 'td'])))]
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for table in tables:
        for row in table.find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if len(cells) < 7:
                continue
            match = GUAP_PROGRAMME.match(cells[0])
            if not match:
                continue
            code, name = match.groups()
            if code.split('.')[1] != levels[review['level']]:
                continue
            values = []
            for value in cells[2:7]:
                values.append(int(value) if re.fullmatch(r'\d{1,5}', value) else 0)
            budget, paid, special, separate, target = values
            main = budget - special - separate - target
            if main < 0:
                raise ValueError('catalog_source_structure_changed')
            title = clean(f'{name} ({cells[1]})' if cells[1] else name)
            if len(title) > 300:
                continue
            key = f'{code}:{title}:full-time'
            if len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=budget, paid_total=paid, special_quota=special,
                          separate_quota=separate, target_quota=target)
            record = _record(key, title, code, 'full-time', totals)
            if budget > 0:
                record['funding'], record['seats'] = 'budget', budget
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            token = hashlib.sha256(f'{title}:full-time'.encode('utf-8')).hexdigest()[:16]
            for category, label, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', main),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:full-time:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form='full-time', funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form='full-time',
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['guap-places-2026-v1'] = guap_places_2026


GUU_FORMS = ('full-time', 'part-time')


def guu_places_2026(doc, review):
    """GUU's official 2026 bachelor/specialist place tables.

    The two tables publish full-time and part-time totals, general budget,
    target, special, separate and paid places. One published row whose columns
    do not close to its total is left unconfirmed instead of being adjusted.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-60' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'Государственный университет управления' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = [table for table in doc.find_all('table')
              if 'Бюджетные места' in clean(' '.join(
                  cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                  for cell in row.find_all(['th', 'td'])))
              and 'Договорные места' in clean(' '.join(
                  cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                  for cell in row.find_all(['th', 'td'])))]
    if len(tables) not in (1, 2):
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for table_index, table in enumerate(tables):
        form = GUU_FORMS[min(table_index, len(GUU_FORMS) - 1)]
        for row in table.find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if len(cells) != 7:
                continue
            match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$', cells[0])
            if not match:
                continue
            code, title = match.groups()
            if code.split('.')[1] != levels[review['level']]:
                continue

            def number(value):
                if value in ('-', '—', '–', ''):
                    return 0
                match = re.match(r'^(\d{1,5})', value)
                return int(match.group(1)) if match else 0

            budget, general, target, special, separate, paid = [number(value) for value in cells[1:7]]
            if budget != general + target + special + separate:
                continue
            if budget + paid == 0:
                continue
            key = f'{code}:{title}:{form}'
            if len(title) > 300 or len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=budget, paid_total=paid, special_quota=special,
                          separate_quota=separate, target_quota=target)
            record = _record(key, title, code, form, totals)
            if budget > 0:
                record['funding'], record['seats'] = 'budget', budget
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            for category, label, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['guu-places-2026-v1'] = guu_places_2026


MAGTU_FORMS = ('full-time', 'part-time', 'extramural')


def magtu_places_2026(doc, review):
    """MAGTU's official 2026 bachelor/specialist budget and commercial table.

    The table publishes budget, commercial and foreign-commercial places for
    each study form; quotas are not part of this document. Only non-zero columns
    become groups.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-120' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'Магнитогорский государственный технический университет' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                                 for cell in row.find_all(['th', 'td'])))
        if 'БЮДЖЕТНЫЙ ПРИЕМ' in header and 'КОММЕРЧЕСКИЙ ПРИЕМ' in header:
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) != 11 or not re.match(r'^\d{2}\.\d{2}\.\d{2}\b', cells[0]):
            continue
        code, name = cells[0].split(' ', 1)
        if code.split('.')[1] != levels[review['level']]:
            continue
        values = []
        for value in cells[2:11]:
            values.append(int(value) if re.fullmatch(r'\d{1,5}', value) else 0)
        title = clean(f'{name} ({cells[1]})' if cells[1] else name)
        key_base = f'{code}:{title}'
        if len(title) > 300 or len(key_base) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        token = hashlib.sha256(key_base.encode('utf-8')).hexdigest()[:16]
        for index, form in enumerate(MAGTU_FORMS):
            budget, paid, foreign = values[index], values[3 + index], values[6 + index]
            if budget + paid + foreign == 0:
                continue
            key = f'{key_base}:{form}'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=budget, paid_total=paid, paid_foreign=foreign)
            record = _record(key, title, code, form, totals)
            if budget > 0:
                record['funding'], record['seats'] = 'budget', budget
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            elif foreign > 0:
                record['funding'], record['seats'] = 'paid', foreign
            for category, label, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', budget),
                    ('general', 'платные места', 'paid', paid),
                    ('foreign-paid', 'иностранные граждане, платные места', 'paid', foreign)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['magtu-places-2026-v1'] = magtu_places_2026


def muctr_places_2026(doc, review):
    """MUCTR's official 2026 full-time bachelor/specialist place table.

    Each row publishes total budget, special, separate, target, main budget and
    paid places. Names can carry a duplicated numeric tail from the source
    layout; that tail is stripped before identity is built.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-223' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'РХТУ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:3]
                                 for cell in row.find_all(['th', 'td'])))
        if 'Контрольные цифры приема' in header and 'По договорам' in header:
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    form = None
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) == 1:
            text = cells[0].casefold()
            if text.startswith('очно-заочная форма обучения'):
                form = 'part-time'
            elif text.startswith('заочная форма обучения'):
                form = 'extramural'
            elif text.startswith('очная форма обучения'):
                form = 'full-time'
            continue
        if len(cells) != 7 or not re.match(r'^\d{2}\.\d{2}\.\d{2}\b', cells[0]):
            continue
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        code, name = cells[0].split(' ', 1)
        if code.split('.')[1] != levels[review['level']]:
            continue
        name = re.sub(r'\s+\d+(?:\s+[-–—\d]+){4,}\s*$', '', name).strip()
        title = clean(name)
        values = []
        for value in cells[1:7]:
            match = re.match(r'^(\d{1,5})', value)
            values.append(int(match.group(1)) if match else 0)
        total, special, separate, target, main, paid = values
        if total != special + separate + target + main:
            raise ValueError('catalog_source_structure_changed')
        key = f'{code}:{title}:{form}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        if total > 0:
            record['funding'], record['seats'] = 'budget', total
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['muctr-places-2026-v1'] = muctr_places_2026


def mephi_places_2026(doc, review):
    """MEPhI's official 2026 Moscow bachelor/specialist place table.

    The table publishes enlarged-group totals, not per-direction seats. Only a
    group with exactly one published direction has an unambiguous programme
    total; multi-direction groups are left unconfirmed. The page does not state a
    study form, so no form or competition group is invented.
    """
    levels = {'bachelor': '03', 'specialist': '05'}
    if review['university_id'] != 'miccedu-165' or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or '2026' not in text or 'МИФИ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    selected = None
    for table in doc.find_all('table'):
        header = clean(' '.join(cell.get_text(' ', strip=True) for row in table.find_all('tr')[:2]
                                 for cell in row.find_all(['th', 'td'])))
        if 'Код и наименование' in header and 'Код' in header:
            selected = table
            break
    if selected is None:
        raise ValueError('catalog_source_structure_changed')
    groups = []
    current = None
    for row in selected.find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) == 4 and re.match(r'^\d{2}\.00\.00\b', cells[0]):
            if current is not None:
                groups.append(current)
            current = dict(directions=[], seats=None)
            if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[2]):
                current['directions'].append((cells[2], cells[1]))
            if re.fullmatch(r'\d{1,5}', cells[3]):
                current['seats'] = int(cells[3])
        elif current is not None and 2 <= len(cells) <= 3 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[1]):
            current['directions'].append((cells[1], cells[0]))
            if len(cells) == 3 and re.fullmatch(r'\d{1,5}', cells[2]):
                current['seats'] = int(cells[2])
    if current is not None:
        groups.append(current)
    records = []
    for group in groups:
        if len(group['directions']) != 1 or group['seats'] is None:
            continue
        code, title = group['directions'][0]
        if code.split('.')[1] != levels[review['level']]:
            continue
        title = clean(title)
        key = f'{code}:{title}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=group['seats'])
        record = _record(key, title, code, None, totals)
        record['funding'], record['seats'] = 'budget', group['seats']
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['mephi-places-2026-v1'] = mephi_places_2026


VSTU_LEVELS = {'bachelor': '03', 'specialist': '05'}


def vstu_places_2026(body, review):
    """VSTU's official 2026 full-time head-university place PDF.

    The one-page table publishes the total, budget, main budget, special,
    separate, target and paid columns. Only the full-time head PDF is covered;
    the separate part-time/extramural PDFs are not merged.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-35' or review['level'] not in VSTU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 1:
        raise ValueError('catalog_source_structure_changed')
    text = pdf.pages[0].extract_text(extraction_mode='layout') or ''
    if 'Количество мест' not in text or '2026' not in text or 'ВолгГТУ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    lines = text.splitlines()
    header = next((line for line in lines if re.search(r'\b5\s+6\s+7\s+8\s+9\s+10\b', line)), None)
    if header is None:
        raise ValueError('catalog_source_structure_changed')
    centers = {}
    for token in ('4', '5', '6', '7', '8', '9', '10'):
        match = re.search(rf'\b{token}\b', header)
        if not match:
            raise ValueError('catalog_source_structure_changed')
        centers[token] = match.start() + len(token) / 2
    order = ['4', '5', '6', '7', '8', '9', '10']
    bounds = [0]
    for index in range(len(order) - 1):
        bounds.append(int((centers[order[index]] + centers[order[index + 1]]) / 2))
    bounds.append(len(header) + 10_000)
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    last_code = None
    for line in lines:
        if not line.strip():
            continue
        prefix = line[:bounds[1]].strip()
        values = [line[bounds[index]:bounds[index + 1]].strip() for index in range(1, 7)]
        if not all(re.fullmatch(r'\d+|', value) for value in values) or not values[0]:
            continue
        match = re.match(r'^(\d+)\s+(.+?)\s+(\d{2}\.\d{2}\.\d{2})\s+(\d+)$', prefix)
        if match:
            title, code, total = match.group(2).strip(), match.group(3), int(match.group(4))
            last_code = code
        else:
            match = re.match(r'^(.+?)\s+(\d+)$', prefix)
            if not match:
                continue
            title, total = match.group(1).strip(), int(match.group(2))
            code = last_code
        if not title or code is None or code.split('.')[1] != VSTU_LEVELS[review['level']]:
            continue
        budget, main, special, separate, target, paid = [int(value) if value else 0 for value in values]
        if total != budget + paid or budget != main + special + separate + target:
            raise ValueError('catalog_source_structure_changed')
        if len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        key = f'{code}:{title}:full-time'
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, 'full-time', totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        token = hashlib.sha256(f'{title}:full-time'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:full-time:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form='full-time', funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form='full-time',
                funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def sfu_guide_2026(body, review):
    """SFU's official 2026 bachelor/specialist guide: head-university seat table.

    The guide publishes one budget total and one paid total per programme row.
    The budget total includes quotas, so it stays a programme total and is not
    relabelled as a general-competition group; only the explicit paid column
    becomes a group. Branch sections are excluded from the head organisation.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-1507' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) < 21:
        raise ValueError('catalog_source_structure_changed')
    texts = [(page.extract_text() or '') for page in pdf.pages]
    front = ' '.join(clean(text) for text in texts[4:7])
    if f'В {review["year"]} году действительны результаты ЕГЭ' not in front or f'{review["year"]}/27' not in front:
        raise ValueError('catalog_campaign_mismatch')
    if ('ОЧНАЯ ФОРМА ОБУЧЕНИЯ' not in texts[6] or 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ' not in texts[17]
            or 'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ' not in texts[19]):
        raise ValueError('catalog_source_structure_changed')
    pattern = re.compile(
        r'(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+(\d{1,4}|[—–-])\s+(\d{1,4}|[—–-])\s+'
        r'(\d{1,3}(?:\s?\d{3})+)', re.S)
    levels = {'bachelor': '03', 'specialist': '05'}
    page_forms = {page: ('full-time' if page <= 17 else 'part-time' if page <= 19 else 'extramural')
                  for page in range(7, 22)}
    records = []
    for page in range(7, 22):
        text = texts[page - 1]
        starts = [0] + [match.end() for match in re.finditer('\n', text)]
        states = []
        branch, form = False, page_forms[page]
        for start in starts:
            end = text.find('\n', start)
            line = text[start:end if end >= 0 else len(text)].strip()
            if 'филиал' in line.casefold():
                branch = True
            if 'Направления подготовки и специальности головного вуза' in line:
                branch = False
            if line == 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ':
                form, branch = 'full-time', False
            if line == 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ':
                form, branch = 'part-time', False
            if line == 'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ':
                form, branch = 'extramural', False
            states.append((start, branch, form))
        for match in pattern.finditer(text):
            state = max((item for item in states if item[0] <= match.start()), key=lambda item: item[0])
            if state[1]:
                continue
            code, title, budget, paid, price = match.groups()
            if code.split('.')[1] != levels[review['level']]:
                continue
            title = re.sub(r'\s+', ' ', title).strip()
            key = f'{code}:{title}:{state[2]}'
            if len(title) > 300 or len(key) > 300:
                # The single 08.03.01 row with seven profiles exceeds the
                # shipped title/source-key limit; it stays unconfirmed.
                continue
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            budget = None if budget in '—–-' else int(budget)
            paid = None if paid in '—–-' else int(paid)
            totals = dict(budget_total=budget, paid_total=paid)
            record = _record(key, title, code, state[2], totals)
            record['funding'] = 'budget' if budget is not None and budget > 0 else 'paid'
            record['seats'] = budget if budget is not None and budget > 0 else paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            if paid is not None:
                token = hashlib.sha256(f'{title}:{state[2]}'.encode('utf-8')).hexdigest()[:16]
                official_id = f'{code}:{state[2]}:general:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=state[2], funding='paid', category='general'),
                    official_id=official_id, title=f'{title} · платные места', study_form=state[2],
                    funding='paid', category='general', seats=paid))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS = {'nntu-metallurgy-brochure-v1': nntu_department_brochure,
                  'sfu-guide-2026-v1': sfu_guide_2026}
PDF_EXTRACTORS['vstu-places-2026-v1'] = vstu_places_2026


def leti_places_2026(body, review):
    """LETI's official 2026/27 full-time bachelor/specialist place PDF.

    Each row publishes total budget, special, separate, target and paid places.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-247' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 2:
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in pdf.pages)
    if '2026/27' not in text or 'очной форме обучения' not in text or 'Количество мест' not in text:
        raise ValueError('catalog_campaign_mismatch')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for line in text.splitlines():
        match = re.match(r'^\s*(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s*$', line)
        if not match:
            continue
        code, title, total, special, separate, target, paid = match.groups()
        if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        values = [0 if value in '-–—' else int(value) for value in (total, special, separate, target, paid)]
        total, special, separate, target, paid = values
        main = total - special - separate - target
        if main < 0:
            raise ValueError('catalog_source_structure_changed')
        title = clean(title)
        key = f'{code}:{title}:full-time'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, 'full-time', totals)
        if total > 0:
            record['funding'], record['seats'] = 'budget', total
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        token = hashlib.sha256(f'{title}:full-time'.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:full-time:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form='full-time', funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}', study_form='full-time',
                funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['leti-places-2026-v1'] = leti_places_2026


MGPPU_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time', 'заочная': 'extramural'}


def mgppu_places_2026(body, review):
    """MGPPU's official 2026/27 budget place PDF.

    The PDF is a multi-line table. A row is accepted only when its total equals
    special + separate + target + main, so layout-shifted rows stay unconfirmed.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-2151' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in pdf.pages)
    if '2026' not in text or '2027' not in text:
        raise ValueError('catalog_campaign_mismatch')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for page_text in (page.extract_text(extraction_mode='layout') or '' for page in pdf.pages):
        code = direction = None
        for line in page_text.splitlines():
            header = re.match(r'^\s*(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s*$', line)
            if header:
                code, direction = header.group(1), clean(header.group(2))
                continue
            data = re.match(r'^\s*\d+\s+(.+?)\s+(очная|очно-заочная|заочная)\s+(\d{1,5})\s+(\d{1,5})\s+(\d{1,5})\s+(\d{1,5})\s+(\d{1,5})', line)
            if not data or code is None:
                continue
            program, form_text, total, special, separate, target, main = data.groups()
            if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
                continue
            total, special, separate, target, main = [int(value) for value in (total, special, separate, target, main)]
            if total != special + separate + target + main:
                continue
            form = MGPPU_FORMS.get(form_text.casefold())
            if form is None:
                continue
            title = clean(f'{direction} ({program})' if program else direction)
            key = f'{code}:{title}:{form}'
            if len(title) > 300 or len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, special_quota=special, separate_quota=separate,
                          target_quota=target)
            record = _record(key, title, code, form, totals)
            record['funding'], record['seats'] = 'budget', total
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            for category, label, seats in (
                    ('general', 'основные бюджетные места', main),
                    ('special-quota', 'особая квота', special),
                    ('separate-quota', 'отдельная квота', separate),
                    ('target-quota', 'целевая квота', target)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:budget:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding='budget', category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form=form,
                    funding='budget', category=category, seats=seats))
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['mgppu-places-2026-v1'] = mgppu_places_2026


def unecon_places_2026(body, review):
    """UNEcon's official 2026/27 budget, paid and foreign-paid place PDF.

    The row text does not expose a reliable study form, so programmes keep a
    null form and no competition group is invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-315' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 4:
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in pdf.pages)
    if '2026-2027' not in text or 'Всего мест на' not in text:
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for line in text.splitlines():
        match = re.match(r'^\s*(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+Всего мест на\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s+(\d{1,5}|[-–—])\s*$', line)
        if not match:
            continue
        code, title, budget, paid, foreign = match.groups()
        if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        budget, paid, foreign = [0 if value in '-–—' else int(value) for value in (budget, paid, foreign)]
        title = clean(title)
        key = f'{code}:{title}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid, paid_foreign=foreign)
        record = _record(key, title, code, None, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        elif foreign > 0:
            record['funding'], record['seats'] = 'paid', foreign
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['unecon-places-2026-v1'] = unecon_places_2026


GSTOU_FORMS = ('full-time', 'part-time', 'extramural')


def gstou_places_2026(body, review):
    """GSTOU's official 2026 bachelor/specialist place PDF.

    Each row publishes full-time, part-time and extramural budget totals. Only
    non-zero form totals become programmes; no quota or paid split is invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-61' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(page.extract_text(extraction_mode='layout') or '' for page in pdf.pages)
    if '2026' not in text or 'Количество мест' not in text:
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for line in text.splitlines():
        match = re.match(r'^\s*(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+(Бакалавр|Специалист|Магистр)\s+(\d+)\s+(\d+)\s+(\d+)\s*$', line, re.I)
        if not match:
            continue
        code, title, _qualification, full_time, part_time, extramural = match.groups()
        if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        title = clean(title)
        if len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        for form, value in zip(GSTOU_FORMS, (full_time, part_time, extramural)):
            seats = int(value)
            if seats == 0:
                continue
            key = f'{code}:{title}:{form}'
            if len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=seats)
            record = _record(key, title, code, form, totals)
            record['funding'], record['seats'] = 'budget', seats
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['gstou-places-2026-v1'] = gstou_places_2026


BMTSU_FORMS = {'Очная': 'full-time', 'Очно-заочная': 'part-time', 'Заочная': 'extramural'}


def bmstu_major_2026(payload, review):
    """BMSTU's official 2026/27 programme record from its public admission API.

    The API publishes one study form per programme and aggregate budget and paid
    place totals. Those totals include quotas, so they stay programme totals: no
    quota split and no competition group is invented.
    """
    if review['university_id'] != 'miccedu-147' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    if not isinstance(payload, dict) or not isinstance(payload.get('additional'), dict):
        raise ValueError('catalog_source_structure_changed')
    additional = payload['additional']
    code = additional.get('code')
    title = clean(additional.get('name') or '')
    if not isinstance(code, str) or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
        raise ValueError('catalog_program_identity_ambiguous')
    if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
        raise ValueError('catalog_university_scope_mismatch')
    if code != review['program_code'] or title != review['program_title']:
        raise ValueError('catalog_source_structure_changed')
    old_points = additional.get('oldPoints')
    if not isinstance(old_points, dict) or '2026' not in old_points:
        raise ValueError('catalog_campaign_mismatch')
    places = payload.get('places')
    if not isinstance(places, list):
        raise ValueError('catalog_source_structure_changed')
    totals = {}
    for place in places:
        if (not isinstance(place, dict) or place.get('title') not in ('Бюджетных', 'Платных')
                or type(place.get('count')) is not int or place['count'] < 0
                or place['title'] in totals):
            raise ValueError('catalog_source_structure_changed')
        totals[place['title']] = place['count']
    if set(totals) != {'Бюджетных', 'Платных'}:
        raise ValueError('catalog_source_structure_changed')
    price = payload.get('price')
    if not isinstance(price, list) or not price or not all(isinstance(item, dict) for item in price):
        raise ValueError('catalog_source_structure_changed')
    forms = {item.get('studyForm') for item in price}
    if len(forms) != 1:
        raise ValueError('catalog_source_structure_changed')
    form = BMTSU_FORMS.get(next(iter(forms)))
    if form is None:
        raise ValueError('catalog_source_structure_changed')
    budget, paid = totals['Бюджетных'], totals['Платных']
    key = f'{code}:{title}'
    if len(title) > 300 or len(key) > 300:
        raise ValueError('catalog_program_identity_ambiguous')
    record = _record(key, title, code, form, dict(budget_total=budget, paid_total=paid))
    if budget > 0:
        record['funding'], record['seats'] = 'budget', budget
    elif paid > 0:
        record['funding'], record['seats'] = 'paid', paid
    return [record]


JSON_EXTRACTORS = {'bmstu-major-2026-v1': bmstu_major_2026}


MIREA_FORMS = {'full-time', 'part-time'}


def mirea_places_2026(payload, review):
    """MIREA's official 2026/27 head-university place table from its public API.

    ``places_budget`` is the published budget total and the quota columns are
    explicitly "в т.ч." parts of it. Three rows publish quotas larger than the
    budget total; they keep their confirmed paid places but no quota split or
    budget group is invented for them.
    """
    if review['university_id'] != 'miccedu-134' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('campaign_label') != '2026/2027':
        raise ValueError('catalog_campaign_mismatch')
    if review.get('study_form') not in MIREA_FORMS:
        raise ValueError('catalog_source_structure_changed')
    form = review['study_form']
    if not isinstance(payload, list):
        raise ValueError('catalog_source_structure_changed')
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    records = []
    for item in payload:
        if not isinstance(item, dict) or not isinstance(item.get('guide_direction'), dict):
            raise ValueError('catalog_source_structure_changed')
        direction = item['guide_direction']
        code = direction.get('code')
        programme = clean(direction.get('program') or '')
        profile = clean(item.get('name') or '')
        if not isinstance(code, str) or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            raise ValueError('catalog_program_identity_ambiguous')
        if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        if not programme:
            raise ValueError('catalog_source_structure_changed')
        title = programme if not profile or profile == programme else f'{programme} ({profile})'
        key = f'{code}:{title}:{form}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        budget = item.get('places_budget')
        paid = item.get('places_paid')
        if type(budget) is not int or budget < 0 or type(paid) is not int or paid < 0:
            raise ValueError('catalog_source_structure_changed')
        combined = item.get('guide_combined_places') or []
        if not isinstance(combined, list):
            raise ValueError('catalog_source_structure_changed')
        if combined:
            special = separate = target = 0
            for part in combined:
                if not isinstance(part, dict) or type(part.get('places_num')) is not int or part['places_num'] < 0:
                    raise ValueError('catalog_source_structure_changed')
                flags = [part.get('is_quota') is True, part.get('is_special') is True, part.get('target_quota') is True]
                if sum(flags) != 1:
                    raise ValueError('catalog_source_structure_changed')
                if flags[0]:
                    special += part['places_num']
                elif flags[1]:
                    separate += part['places_num']
                else:
                    target += part['places_num']
        else:
            special = item.get('places_exclusive') or 0
            separate = item.get('places_special') or 0
            if type(special) is not int or special < 0 or type(separate) is not int or separate < 0:
                raise ValueError('catalog_source_structure_changed')
            target_items = item.get('guide_target_places') or []
            if not isinstance(target_items, list):
                raise ValueError('catalog_source_structure_changed')
            target = 0
            for part in target_items:
                if not isinstance(part, dict) or type(part.get('places')) is not int or part['places'] < 0:
                    raise ValueError('catalog_source_structure_changed')
                target += part['places']
        main = budget - special - separate - target
        if main < 0:
            totals = dict(budget_total=budget, paid_total=paid)
            seats = (('budget', budget) if budget > 0 else ('paid', paid) if paid > 0 else (None, None))
        else:
            totals = dict(budget_total=budget, special_quota=special, separate_quota=separate,
                          target_quota=target, paid_total=paid)
            seats = (('budget', budget) if budget > 0 else ('paid', paid) if paid > 0 else (None, None))
        record = _record(key, title, code, form, totals)
        record['funding'], record['seats'] = seats
        if main >= 0:
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            for category, label, funding, value in (
                    ('general', 'основные бюджетные места', 'budget', main),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if value == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label}', study_form=form,
                    funding=funding, category=category, seats=value))
        elif paid > 0:
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            official_id = f'{code}:{form}:paid:general:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding='paid', category='general'),
                official_id=official_id, title=f'{title} · платные места', study_form=form,
                funding='paid', category='general', seats=paid))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


JSON_EXTRACTORS['mirea-places-2026-v1'] = mirea_places_2026


MIIT_FORMS = {'Очная': 'full-time', 'Очно-заочная': 'part-time', 'Заочная': 'extramural'}
MIIT_LEVELS = {'bachelor': '03', 'specialist': '05'}


def miit_places_2026(payload, review):
    """RUT (MIIT)'s official 2026 admission-plan API.

    The API publishes a budget total and paid places per competitive group.  It
    does not publish numeric special/target quota plans, so no competition group
    is invented.  Groups whose code/name/form identity is repeated are left
    unconfirmed instead of being merged or summed.
    """
    if review['university_id'] != 'miccedu-1566' or review['level'] not in MIIT_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    if not isinstance(payload, dict) or not isinstance(payload.get('result'), list):
        raise ValueError('catalog_source_structure_changed')
    groups = []
    for institute in payload['result']:
        if not isinstance(institute, dict) or not isinstance(institute.get('concourseGroups'), list):
            raise ValueError('catalog_source_structure_changed')
        for group in institute['concourseGroups']:
            if not isinstance(group, dict):
                raise ValueError('catalog_source_structure_changed')
            groups.append(group)
    middle = MIIT_LEVELS[review['level']]
    selected = []
    for group in groups:
        code = group.get('specQualifier')
        name = clean(group.get('specName') or '')
        if not isinstance(code, str) or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            continue
        if code.split('.')[1] != middle or 'Дополнительный набор' in name:
            continue
        form_text = group.get('ktName')
        form = MIIT_FORMS.get(form_text)
        if form is None:
            continue
        if group.get('year') != '2026':
            raise ValueError('catalog_campaign_mismatch')
        selected.append((code, name, form, group))
    counts = Counter((code, name, form) for code, name, form, _ in selected)
    records = []
    for code, name, form, group in selected:
        key = f'{code}:{name}:{form}'
        if counts[(code, name, form)] != 1:
            continue
        if len(name) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        plan = group.get('planNumbers')
        integers = plan.get('integers') if isinstance(plan, dict) else None
        if not isinstance(integers, dict):
            raise ValueError('catalog_source_structure_changed')
        values = {}
        for field in ('BUDGET', 'PAID', 'ALL'):
            item = integers.get(field)
            value = item.get('PLAN') if isinstance(item, dict) else None
            if value is None:
                value = 0
            if type(value) is not int or value < 0:
                raise ValueError('catalog_source_structure_changed')
            values[field] = value
        budget, paid, total = values['BUDGET'], values['PAID'], values['ALL']
        if total != budget + paid:
            raise ValueError('catalog_source_structure_changed')
        if budget == 0 and paid == 0:
            continue
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, name, code, form, dict(budget_total=budget, paid_total=paid))
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


JSON_EXTRACTORS['miit-places-2026-v1'] = miit_places_2026


MADI_TABLES = {
    '1': ('full-time', 'budget'), '2': ('full-time', 'paid'),
    '3': ('part-time', 'budget'), '4': ('part-time', 'paid'),
    '5': ('extramural', 'budget'), '6': ('extramural', 'paid'),
}
MADI_LEVELS = {'bachelor': '03', 'specialist': '05'}


def madi_places_2026(doc, review):
    """MADI's official 2026 bachelor/specialist admission-plan page.

    The page publishes budget and paid totals.  Its quota/general columns are
    published after redistribution of unused quotas and do not reconcile to the
    budget total, so only the reconciled totals are kept and no competition
    group is invented.
    """
    if review['university_id'] != 'miccedu-132' or review['level'] not in MADI_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if '2026' not in page_text or ('План приема' not in page_text and 'План приёма' not in page_text):
        raise ValueError('catalog_campaign_mismatch')
    script = None
    for tag in doc.find_all('script'):
        text = tag.get_text()
        if 'const data = {' in text:
            script = text
            break
    if script is None:
        raise ValueError('catalog_source_structure_changed')
    start = script.find('const data = {')
    end = script.find('};', start)
    if start < 0 or end < 0:
        raise ValueError('catalog_source_structure_changed')
    block = script[start:end + 2]
    middle = MADI_LEVELS[review['level']]
    programs = {}
    for table_match in re.finditer(r't(\d+):\s*\[(.*?)\n\s*\]', block, re.S):
        table = table_match.group(1)
        if table not in MADI_TABLES:
            continue
        form, funding = MADI_TABLES[table]
        for row in re.findall(r'\{([^{}]*)\}', table_match.group(2)):
            fields = {}
            for field, string, number in re.findall(r'(\w+):\s*(?:"([^"]*)"|(\d+))', row):
                fields[field] = string if string else int(number)
            code = fields.get('code')
            name = clean(fields.get('name') or '')
            if not isinstance(code, str) or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
                raise ValueError('catalog_source_structure_changed')
            if code.split('.')[1] != middle:
                continue
            if not name:
                raise ValueError('catalog_source_structure_changed')
            identity = (code, name, form)
            item = programs.setdefault(identity, {'budget': None, 'paid': None})
            if funding == 'budget':
                if type(fields.get('total')) is not int or item['budget'] is not None:
                    raise ValueError('catalog_source_structure_changed')
                item['budget'] = fields['total']
            else:
                if type(fields.get('paid')) is not int or item['paid'] is not None:
                    raise ValueError('catalog_source_structure_changed')
                item['paid'] = fields['paid']
    records = []
    for (code, name, form), item in programs.items():
        budget = item['budget'] or 0
        paid = item['paid'] or 0
        if budget == 0 and paid == 0:
            continue
        key = f'{code}:{name}:{form}'
        if len(name) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, name, code, form, dict(budget_total=budget, paid_total=paid))
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['madi-places-2026-v1'] = madi_places_2026


MTUCI_FORMS = {'Очная': 'full-time', 'Очно-заочная': 'part-time', 'Заочная': 'extramural'}


def mtuci_program_2026(doc, review):
    """MTUCI's official 2026/27 programme page, one reviewed programme per page.

    The page publishes budget, paid, target and study form. The source was
    captured manually because the site's robots.txt denies the batch fetcher;
    the original bytes are pinned in the review.
    """
    if review['university_id'] != 'miccedu-1593' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if '2026' not in text or 'Общее количество бюджетных мест' not in text:
        raise ValueError('catalog_campaign_mismatch')
    h1 = doc.find('h1')
    title = clean(h1.get_text(' ', strip=True)) if h1 else ''
    code = review['program_code']
    if title != review['program_title'] or code not in text:
        raise ValueError('catalog_source_structure_changed')
    budget = re.search(r'Общее количество бюджетных мест\s+(\d+)', text)
    paid = re.search(r'Общее количество платных мест\s+(\d+)', text)
    form_text = re.search(r'Форма обучения\s+(Очная|Очно-заочная|Заочная)', text)
    target = re.search(r'Количество мест на целевое обучение\s+(\d+)', text)
    if not budget or not paid or not form_text:
        raise ValueError('catalog_source_structure_changed')
    form = MTUCI_FORMS.get(form_text.group(1))
    if form is None or form != review['study_form']:
        raise ValueError('catalog_source_structure_changed')
    total = int(budget.group(1))
    paid_total = int(paid.group(1))
    target_quota = int(target.group(1)) if target else 0
    main = total - target_quota
    if main < 0:
        raise ValueError('catalog_source_structure_changed')
    key = f'{code}:{title}:{form}'
    totals = dict(budget_total=total, paid_total=paid_total, target_quota=target_quota)
    record = _record(key, title, code, form, totals)
    if total > 0:
        record['funding'], record['seats'] = 'budget', total
    elif paid_total > 0:
        record['funding'], record['seats'] = 'paid', paid_total
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
    for category, label, funding, seats in (
            ('general', 'основные бюджетные места', 'budget', main),
            ('target-quota', 'целевая квота', 'budget', target_quota),
            ('general', 'платные места', 'paid', paid_total)):
        if seats == 0:
            continue
        official_id = f'{code}:{form}:{funding}:{category}:{token}'
        record['groups'].append(dict(
            id=competition_group_id(campaign, review['source_namespace'], official_id,
                                    study_form=form, funding=funding, category=category),
            official_id=official_id, title=f'{title} · {label}', study_form=form,
            funding=funding, category=category, seats=seats))
    return [record]


EXTRACTORS['mtuci-program-2026-v1'] = mtuci_program_2026


MGSU_FORMS = {'Очная форма обучения:': 'full-time', 'Очно-заочная форма обучения:': 'part-time',
              'Заочная форма обучения': 'extramural', 'Заочная форма обучения:': 'extramural'}
MGSU_LEVELS = {'bachelor': '03', 'specialist': '05'}


def mgsu_plan_2026(doc, review):
    """MGSU's official 2026/27 head-organisation admission plan.

    The plan publishes a reconciled budget split into target, separate, special
    and general seats.  Its paid-contract columns are published as "-" for every
    head programme, so paid places stay unset instead of being read as zero.
    Branch rows marked "(МФ)" are outside the head organisation and stay out.
    """
    if review['university_id'] != 'miccedu-144' or review['level'] not in MGSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if '2026-2027 учебном году' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    header = clean(table.get_text(' ', strip=True))
    if 'Контрольные цифры приема' not in header or 'По договорам об оказании платных образовательных услуг' not in header:
        raise ValueError('catalog_source_structure_changed')
    middle = MGSU_LEVELS[review['level']]

    def number(value):
        value = clean(value)
        if value in ('', '-', '—'):
            return 0
        if not re.fullmatch(r'\d{1,7}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    form = None
    records = []
    for row in table.find_all('tr'):
        cells = [c.get_text(' ', strip=True) for c in row.find_all(['th', 'td'])]
        if len(cells) == 1 and cells[0] in MGSU_FORMS:
            form = MGSU_FORMS[cells[0]]
            continue
        if len(cells) != 9 or form is None:
            continue
        raw_code = cells[0]
        if '(МФ)' in raw_code:
            continue
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', raw_code):
            continue
        if raw_code.split('.')[1] != middle:
            continue
        name = clean(cells[1])
        total, target, separate, special, general, paid, foreign = map(number, cells[2:])
        if total != target + separate + special + general:
            raise ValueError('catalog_source_structure_changed')
        if paid or foreign:
            raise ValueError('catalog_source_structure_changed')
        if total == 0:
            continue
        if not name:
            raise ValueError('catalog_source_structure_changed')
        key = f'{raw_code}:{name}:{form}'
        if len(name) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, target_quota=target,
                      separate_quota=separate, special_quota=special)
        record = _record(key, name, raw_code, form, totals)
        record['funding'], record['seats'] = 'budget', total
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(f'{name}:{form}'.encode('utf-8')).hexdigest()[:16]
        for category, label, seats in (
                ('general', 'основные бюджетные места', general),
                ('special-quota', 'особая квота', special),
                ('separate-quota', 'отдельная квота', separate),
                ('target-quota', 'целевая квота', target)):
            if seats == 0:
                continue
            official_id = f'{raw_code}:{form}:budget:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding='budget', category=category),
                official_id=official_id, title=f'{name} — {label}', study_form=form,
                funding='budget', category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['mgsu-plan-2026-v1'] = mgsu_plan_2026


MIET_LEVELS = {'bachelor': '03'}


def miet_plan_2026(doc, review):
    """MIET's official 2026 bachelor admission-plan table.

    The page title has already been advanced to the next campaign, but the
    reviewed table is explicitly captioned for 2026 and reconciles to 955
    full-time plus 11 part-time budget places.  Two continuation lines are
    assigned to the form column that makes that published total reconcile.
    No paid or quota split is published here, so only budget totals are kept.
    """
    if review['university_id'] != 'miccedu-140' or review['level'] not in MIET_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'ПЛАН ПРИЕМА НА ОБУЧЕНИЕ НА 1 КУРС' not in page_text or 'В 2026 ГОДУ' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    header = clean(table.get_text(' ', strip=True))
    for marker in ('Количество бюджетных мест', 'Очная форма обучения', 'Очно-заочная форма обучения'):
        if marker not in header:
            raise ValueError('catalog_source_structure_changed')
    middle = MIET_LEVELS[review['level']]

    def number(value):
        value = clean(value)
        if value in ('', '-', '—'):
            return 0
        if not re.fullmatch(r'\d{1,7}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    programs = []
    declared = None
    for row in table.find_all('tr'):
        cells = [c.get_text(' ', strip=True) for c in row.find_all(['th', 'td'])]
        if len(cells) == 6 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[1]):
            programs.append(dict(code=cells[1], name=clean(cells[2]),
                                 full=number(cells[4]), part=number(cells[5]), extras=[]))
            continue
        if len(cells) == 2 and re.fullmatch(r'\d{1,7}', cells[1]) and programs:
            programs[-1]['extras'].append(int(cells[1]))
            continue
        if len(cells) == 3 and cells[0].startswith('Итого'):
            declared = (number(cells[1]), number(cells[2]))
    if declared is None or not programs:
        raise ValueError('catalog_source_structure_changed')

    extras = []
    for index, program in enumerate(programs):
        if program['code'].split('.')[1] != middle:
            raise ValueError('catalog_source_structure_changed')
        if len(program['name']) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        extras.extend((index, value) for value in program['extras'])
    base_full = sum(program['full'] for program in programs)
    base_part = sum(program['part'] for program in programs)
    solutions = []
    for mask in range(1 << len(extras)):
        full, part = base_full, base_part
        for bit, (_, value) in zip(range(len(extras)), extras):
            if mask >> bit & 1:
                part += value
            else:
                full += value
        if (full, part) == declared:
            solutions.append(mask)
    if len(solutions) != 1:
        raise ValueError('catalog_source_structure_changed')
    mask = solutions[0]
    for bit, (index, value) in enumerate(extras):
        if mask >> bit & 1:
            programs[index]['part'] += value
        else:
            programs[index]['full'] += value

    records = []
    for program in programs:
        for form, seats in (('full-time', program['full']), ('part-time', program['part'])):
            if seats == 0:
                continue
            key = f'{program["code"]}:{program["name"]}:{form}'
            if len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            record = _record(key, program['name'], program['code'], form,
                             dict(budget_total=seats))
            record['funding'], record['seats'] = 'budget', seats
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['miet-plan-2026-v1'] = miet_plan_2026


MGTU_GA_FORMS = {'ОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'full-time',
                 'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'extramural',
                 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'part-time'}
MGTU_GA_SECTIONS = {'Программы бакалавриата': 'bachelor',
                    'Программы специалитета': 'specialist',
                    'Программы магистратуры': 'master'}
MGTU_GA_LEVELS = {'bachelor': '03', 'specialist': '05'}
MGTU_GA_TOTALS = {'Всего по программам бакалавриата', 'Всего по программам специалитета'}


def mgtu_ga_plan_2026(doc, review):
    """MGTU GA's civil-aviation 2026/27 head-organisation admission plan.

    The plan publishes, for the head organisation only, the budget total split
    into general, special, separate and target seats, plus paid places. Branch
    sections are outside the head organisation and stay out. Each programme row
    is followed by its published budget total, which is reconciled against the
    quota columns; section totals are reconciled as well.
    """
    if review['university_id'] != 'miccedu-1739' or review['level'] not in MGTU_GA_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'в МГТУ ГА в 2026/27 учебном году' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    header = clean(table.get_text(' ', strip=True))
    for marker in ('Контрольные цифры приема', 'Количество мест по договорам',
                   'Отдельная квота', 'Особая квота'):
        if marker not in header:
            raise ValueError('catalog_source_structure_changed')

    def number(value):
        value = clean(value)
        if value in ('', '-', '—'):
            return 0
        if not re.fullmatch(r'\d{1,5}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    def sums(rows):
        return tuple(sum(row[name] for row in rows)
                     for name in ('separate', 'special', 'target', 'general', 'paid'))

    form = None
    section = None
    head = False
    pending_row = None
    pending_section = None
    section_rows = []
    records = []
    for row in table.find_all('tr'):
        cells = [clean(c.get_text(' ', strip=True)) for c in row.find_all(['th', 'td'])]
        if len(cells) == 1:
            cell = cells[0]
            if cell in MGTU_GA_FORMS:
                form = MGTU_GA_FORMS[cell]
                section = None
                head = False
                pending_row = pending_section = None
                section_rows = []
                continue
            if 'МГТУ ГА' in cell and 'филиал' not in cell:
                head = True
                section = None
                pending_row = pending_section = None
                section_rows = []
                continue
            if 'филиал МГТУ ГА' in cell:
                head = False
                section = None
                pending_row = pending_section = None
                section_rows = []
                continue
            if cell in MGTU_GA_SECTIONS:
                section = MGTU_GA_SECTIONS[cell]
                pending_row = pending_section = None
                section_rows = []
                continue
            if re.fullmatch(r'\d{1,7}', cell):
                if pending_row is not None:
                    total = int(cell)
                    if total != pending_row['total']:
                        raise ValueError('catalog_source_structure_changed')
                    if pending_row['total'] > 0 or pending_row['paid'] > 0:
                        records.append(pending_row['record'])
                    section_rows.append(pending_row)
                    pending_row = None
                    continue
                if pending_section is not None:
                    if int(cell) != pending_section:
                        raise ValueError('catalog_source_structure_changed')
                    pending_section = None
                    continue
            continue
        if len(cells) == 7 and head and section in MGTU_GA_LEVELS and form:
            if pending_row is not None:
                raise ValueError('catalog_source_structure_changed')
            label = cells[1]
            if label.rstrip(' :') in MGTU_GA_TOTALS:
                if section == review['level']:
                    declared = tuple(number(value) for value in cells[2:7])
                    if declared != sums(section_rows):
                        raise ValueError('catalog_source_structure_changed')
                    pending_section = sum(row['total'] for row in section_rows)
                continue
            if section != review['level']:
                continue
            if not re.fullmatch(r'\d+', cells[0]):
                continue
            code_match = re.search(r'(\d{2}\.\d{2}\.\d{2})\s*$', label)
            if not code_match:
                continue
            code = code_match.group(1)
            if code.split('.')[1] != MGTU_GA_LEVELS[section]:
                continue
            title = label[:code_match.start()].strip()
            if not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            separate, special, target, general, paid = (
                number(value) for value in cells[2:7])
            total = separate + special + target + general
            key = f'{code}:{title}:{form}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, paid_total=paid,
                          special_quota=special, separate_quota=separate,
                          target_quota=target)
            record = _record(key, title, code, form, totals)
            if total > 0:
                record['funding'], record['seats'] = 'budget', total
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(f'{title}:{form}'.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
            pending_row = dict(record=record, total=total, paid=paid,
                               separate=separate, special=special, target=target,
                               general=general)
    if pending_row is not None or not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['mgtu-ga-plan-2026-v1'] = mgtu_ga_plan_2026


TIMIRYAZEV_LEVELS = {'bachelor': '03', 'specialist': '05'}
TIMIRYAZEV_TOTALS = {'bachelor': 1686, 'specialist': 188}


def timiryazev_programs_2026(doc, review):
    """Timiryazev Academy's official 2026 programme and budget-place list.

    The JSON list is the university's own admission-programme feed. Its total
    full-time budget places reconcile with the official 2026/27 KCP PDF: 1,686
    bachelor plus 188 specialist places. Paid places and quota splits are only
    published in that PDF and are not machine-readable here, so they stay unset.
    """
    if review['university_id'] != 'miccedu-1640' or review['level'] not in TIMIRYAZEV_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    if not isinstance(doc, list) or len(doc) != 59:
        raise ValueError('catalog_source_structure_changed')
    total_budget = 0
    for item in doc:
        if not isinstance(item, dict) or item.get('level') != 'bakspec':
            raise ValueError('catalog_source_structure_changed')
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', str(item.get('code', ''))):
            raise ValueError('catalog_source_structure_changed')
        if not isinstance(item.get('name'), str) or not item['name'].strip():
            raise ValueError('catalog_source_structure_changed')
        if not isinstance(item.get('profile'), str):
            raise ValueError('catalog_source_structure_changed')
        formats = item.get('study_formats_data')
        if not isinstance(formats, dict):
            raise ValueError('catalog_source_structure_changed')
        full_time = formats.get('full_time')
        if full_time is None:
            continue
        if not isinstance(full_time, dict):
            raise ValueError('catalog_source_structure_changed')
        budget = full_time.get('budget_places')
        if not isinstance(budget, int) or isinstance(budget, bool) or budget < 0:
            raise ValueError('catalog_invalid_places')
        total_budget += budget
    if total_budget != 1874:
        raise ValueError('catalog_source_structure_changed')

    middle = TIMIRYAZEV_LEVELS[review['level']]
    records = []
    for item in doc:
        code = item['code']
        if code.split('.')[1] != middle:
            continue
        full_time = (item.get('study_formats_data') or {}).get('full_time') or {}
        budget = full_time.get('budget_places') or 0
        if budget == 0:
            continue
        name = clean(item['name'])
        profile = clean(item['profile'])
        title = name if not profile or profile.casefold() == name.casefold() else f'{name} — {profile}'
        key = f'{code}:{title}:full-time'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, code, 'full-time', dict(budget_total=budget))
        record['funding'], record['seats'] = 'budget', budget
        records.append(record)
    if sum(record['seats'] for record in records) != TIMIRYAZEV_TOTALS[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


JSON_EXTRACTORS['timiryazev-programs-2026-v1'] = timiryazev_programs_2026


ROSUNIMED_FORMS = {'очная': 'full-time', 'заочная': 'extramural',
                   'очно-заочная': 'part-time'}
ROSUNIMED_SECTIONS = {'СПЕЦИАЛИТЕТ': 'specialist', 'БАКАЛАВРИАТ': 'bachelor',
                      'МАГИСТРАТУРА': 'master'}
ROSUNIMED_LEVEL_CODES = {'bachelor': '03', 'specialist': '05'}


def rosunimed_plan_2026(doc, review):
    """Russian University of Medicine's 2026/27 budget place plan with quotas.

    The official plan publishes one row per code, programme and study form with
    the total budget places plus the special, separate, target and
    general-competition columns. Every row must close to its published total.
    Paid places are published on a separate official page and stay unset here so
    that one programme keeps one identity; the master's section is out of scope.
    """
    if review['university_id'] != 'miccedu-1610' or review['level'] not in ROSUNIMED_LEVEL_CODES:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if '2026/27 учебный год' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[0].find_all('tr')
    if len(rows) != 15:
        raise ValueError('catalog_source_structure_changed')
    header = [clean(cell.get_text(' ', strip=True)) for cell in rows[0].find_all(['th', 'td'])]
    expected = ['Код', 'Направление подготовки (специальности)', 'Форма обучения',
                'Всего', 'Места в пределах особой квоты',
                'Места в пределах отдельной квоты',
                'Места в пределах целевой квоты *',
                'Места в рамках контрольных цифр приема (по общему конкурсу)']
    if header != expected:
        raise ValueError('catalog_source_structure_changed')

    def number(value):
        value = clean(value)
        if value in ('-', '—', '–'):
            return 0
        if not re.fullmatch(r'\d{1,4}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    section = None
    records = []
    for row in rows[1:]:
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) == 1:
            section = ROSUNIMED_SECTIONS.get(cells[0])
            continue
        if len(cells) != 8 or section is None:
            raise ValueError('catalog_source_structure_changed')
        if section not in ROSUNIMED_LEVEL_CODES:
            continue
        if section != review['level']:
            continue
        code, title, form_text, total_text, special_text, separate_text, target_text, general_text = cells
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            raise ValueError('catalog_source_structure_changed')
        if code.split('.')[1] != ROSUNIMED_LEVEL_CODES[section]:
            raise ValueError('catalog_source_structure_changed')
        form = ROSUNIMED_FORMS.get(form_text.casefold())
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        total = number(total_text)
        special = number(special_text)
        separate = number(separate_text)
        target = number(target_text)
        general = number(general_text)
        if total <= 0 or total != special + separate + target + general:
            raise ValueError('catalog_source_structure_changed')
        title = clean(title)
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        key = f'{code}:{title}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        record['funding'], record['seats'] = 'budget', total
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
        for category, label_text, seats in (
                ('general', 'основные бюджетные места', general),
                ('special-quota', 'особая квота', special),
                ('separate-quota', 'отдельная квота', separate),
                ('target-quota', 'целевая квота', target)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:budget:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding='budget', category=category),
                official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                funding='budget', category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['rosunimed-plan-2026-v1'] = rosunimed_plan_2026


MGLU_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time',
              'заочная': 'extramural'}
MGLU_LEVELS = {'bachelor': '03', 'specialist': '05'}


def mglu_places_2026(doc, review):
    """Moscow State Linguistic University's 2026 bachelor/specialist place plan.

    The official page publishes net budget places, contract places and the
    separate, special and target quotas for each direction. A study form is
    stated in the direction label only for the Linguistics variants; an
    unstated form stays unknown and receives no competition groups instead of an
    inferred one. The master's and doctoral tables are out of scope.
    """
    if review['university_id'] != 'miccedu-141' or review['level'] not in MGLU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест для приема 2026' not in page_text or 'Бакалавриат и специалитет' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 3:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[0].find_all('tr')
    if len(rows) != 18:
        raise ValueError('catalog_source_structure_changed')
    header = [clean(cell.get_text(' ', strip=True)) for cell in rows[0].find_all(['th', 'td'])]
    expected = ['Направление подготовки', 'бюджет (за вычетом квот)', 'договор',
                'отдельная квота', 'особая квота', 'целевая квота']
    if header != expected:
        raise ValueError('catalog_source_structure_changed')

    def value(cell):
        # The target cell carries a footnote superscript, not a second number.
        for sup in cell.find_all('sup'):
            sup.decompose()
        text = clean(cell.get_text(' ', strip=True))
        if text in ('-', '—', '–'):
            return None
        if not re.fullmatch(r'\d{1,4}', text):
            raise ValueError('catalog_invalid_places')
        return int(text)

    records = []
    for row in rows[1:]:
        cells = row.find_all(['th', 'td'])
        if len(cells) != 6:
            raise ValueError('catalog_source_structure_changed')
        first = cells[0].find('p')
        label = clean((first or cells[0]).get_text(' ', strip=True))
        if not label:
            raise ValueError('catalog_source_structure_changed')
        level = 'specialist' if label.casefold().endswith('(специалитет)') else 'bachelor'
        if level != review['level']:
            continue
        form_match = re.search(r'\((очная|очно-заочная|заочная)\)$', label, re.IGNORECASE)
        form = MGLU_FORMS[form_match.group(1).casefold()] if form_match else None
        title = clean(label[:form_match.start()]) if form_match else label
        if title.casefold().endswith('(специалитет)'):
            title = clean(title[:-len('(специалитет)')])
        budget = value(cells[1])
        paid = value(cells[2])
        separate = value(cells[3]) or 0
        special = value(cells[4]) or 0
        target = value(cells[5]) or 0
        totals = {}
        budget_total = None
        if budget is not None:
            budget_total = budget + separate + special + target
            totals.update(budget_total=budget_total, special_quota=special,
                          separate_quota=separate, target_quota=target)
        if paid is not None:
            totals['paid_total'] = paid
        if not totals:
            raise ValueError('catalog_incomplete_document')
        key = f'{title}:{form or "unknown"}'
        if len(title) > 300 or len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, None, form, totals)
        if budget_total:
            record['funding'], record['seats'] = 'budget', budget_total
        elif paid:
            record['funding'], record['seats'] = 'paid', paid
        else:
            raise ValueError('catalog_incomplete_document')
        if form:
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', budget or 0),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid or 0)):
                if seats == 0:
                    continue
                official_id = f'{title}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['mglu-places-2026-v1'] = mglu_places_2026


MARHI_FORMS = {'ДНЕВНОЕ': 'full-time', 'ВЕЧЕРНЕЕ': 'part-time'}


def marhi_plan_2026(doc, review):
    """Moscow Architectural Institute's 2026 bachelor place plan.

    The official page publishes, per study form and direction, the budget total
    and commercial places. Budget totals are exact. Commercial places are stated
    only as "не менее N", so no exact paid total is published and paid stays
    unset; the quota rules are percentages of the budget total, not counts, so
    no quota seats or competition groups are invented.
    """
    if review['university_id'] != 'miccedu-133' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест для приема на I курс' not in page_text or 'БАКАЛАВРИАТ' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.select('table.MsoTableGrid')
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[1].find_all('tr')
    if len(rows) != 27:
        raise ValueError('catalog_source_structure_changed')
    direction_index = next((index for index, row in enumerate(rows)
                            if clean(row.get_text(' ', strip=True)).startswith('Направления подготовки')), None)
    if direction_index is None or direction_index + 1 >= len(rows):
        raise ValueError('catalog_source_structure_changed')
    directions = {}
    for cell in rows[direction_index + 1].find_all(['td', 'th'], recursive=False):
        text = cell.get_text('\n', strip=True)
        for match in re.finditer(r'([А-ЯЁ][^\n]*?)\n(\d{2}\.\d{2}\.\d{2})\n', text):
            title = clean(match.group(1))
            directions[title.casefold()] = (match.group(2), title)
    if set(directions) != {'архитектура', 'дизайн архитектурной среды'}:
        raise ValueError('catalog_source_structure_changed')
    places_index = next((index for index, row in enumerate(rows)
                         if clean(row.get_text(' ', strip=True)).startswith('Количество мест')), None)
    if places_index is None or places_index + 1 >= len(rows):
        raise ValueError('catalog_source_structure_changed')
    places_row = rows[places_index + 1]
    if len(places_row.find_all(['td', 'th'], recursive=False)) != 2:
        raise ValueError('catalog_source_structure_changed')

    records = []
    for cell, form in zip(places_row.find_all(['td', 'th'], recursive=False),
                          ('full-time', 'part-time')):
        lines = [clean(line) for line in cell.get_text('\n', strip=True).splitlines() if clean(line)]
        budget_start = next((index for index, line in enumerate(lines)
                             if line.startswith('Бюджетные места')), None)
        quota_end = next((index for index, line in enumerate(lines)
                          if line.startswith('Квота приема')), None)
        commercial_start = next((index for index, line in enumerate(lines)
                                 if line.startswith('Коммерческие места')), None)
        if budget_start is None or commercial_start is None or commercial_start <= budget_start:
            raise ValueError('catalog_source_structure_changed')
        budget_end = quota_end if quota_end is not None and quota_end > budget_start else commercial_start
        budget_text = '\n'.join(lines[budget_start:budget_end])
        budget_pairs = [(clean(match.group(1).replace('\n', ' ')), int(match.group(2)))
                        for match in re.finditer(r'([А-ЯЁ][А-ЯЁ \n-]*?)\n-\s*(\d+)\s*-', budget_text)]
        commercial_text = '\n'.join(lines[commercial_start:])
        commercial_names = [clean(match.group(1)) for match in
                            re.finditer(r'([А-Яа-яЁё][^\n]*?)\nне менее\n\d+\nмест', commercial_text)]
        for name, seats in budget_pairs:
            info = directions.get(name.casefold())
            if info is None or seats <= 0:
                raise ValueError('catalog_source_structure_changed')
            code, title = info
            key = f'{code}:{title}:{form}'
            totals = dict(budget_total=seats)
            record = _record(key, title, code, form, totals)
            record['funding'], record['seats'] = 'budget', seats
            records.append(record)
        if not budget_pairs:
            for name in commercial_names:
                info = directions.get(name.casefold())
                if info is None:
                    raise ValueError('catalog_source_structure_changed')
                code, title = info
                key = f'{code}:{title}:{form}'
                records.append(_record(key, title, code, form, None))
    if len(records) != 3 or len({record['source_key'] for record in records}) != 3:
        raise ValueError('catalog_source_structure_changed')
    if sum(record['admission_totals']['budget_total'] for record in records
           if record['admission_totals']) != 175:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['marhi-plan-2026-v1'] = marhi_plan_2026


RGH_PU_LEVELS = {'bachelor': '03', 'specialist': '05'}
RGH_PU_TOTALS = {'bachelor': (179, 134), 'specialist': (85, 55)}


def rghpu_places_2026(body, review):
    """Stroganov University's 2026 bachelor/specialist place appendix.

    The official PDF appendix publishes one row per direction with the budget
    total, special, separate and target quotas, the main-competition places and
    the paid places. The document does not state a study form, so the form stays
    unknown and no competition groups are invented; every row is reconciled
    against its budget total and total places.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-159' or review['level'] not in RGH_PU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    pages = [page.extract_text(extraction_mode='layout') for page in pdf.pages]
    if any(page is None for page in pages):
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(pages)
    if '2026/2027 учебный год' not in text:
        raise ValueError('catalog_campaign_mismatch')
    if 'ПО ПРОГРАММАМ БАКАЛАВРИАТА' not in text or 'ПО ПРОГРАММАМ СПЕЦИАЛИТЕТА' not in text:
        raise ValueError('catalog_source_structure_changed')
    specialist_start = next(index for index, page in enumerate(pages)
                            if 'ПО ПРОГРАММАМ СПЕЦИАЛИТЕТА' in page)
    records = []
    for page_index, page in enumerate(pages):
        level = 'bachelor' if page_index < specialist_start else 'specialist'
        if level != review['level']:
            continue
        lines = page.splitlines()
        for position, line in enumerate(lines):
            match = re.search(r'(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+(?:бюджетных|Всего)', line)
            if not match:
                continue
            code = match.group(1)
            title = clean(match.group(2))
            if code.split('.')[1] != RGH_PU_LEVELS[level] or not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            numbers = None
            for candidate in lines[position + 1:position + 9]:
                tail = re.search(r'((?:\d{1,4}\s+){5,6}\d{1,4})\s*$', candidate)
                if tail:
                    tokens = tail.group(1).split()
                    numbers = [int(token) for token in tokens]
                    break
            if numbers is None:
                raise ValueError('catalog_source_structure_changed')
            if len(numbers) == 7:
                total, target, special, separate, main, paid, seats_total = numbers
            elif len(numbers) == 6:
                total, special, separate, main, paid, seats_total = numbers
                target = 0
            else:
                raise ValueError('catalog_source_structure_changed')
            if total <= 0 or total != special + separate + main + target:
                raise ValueError('catalog_source_structure_changed')
            if seats_total != total + paid:
                raise ValueError('catalog_source_structure_changed')
            key = f'{code}:{title}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, special_quota=special,
                          separate_quota=separate, target_quota=target, paid_total=paid)
            record = _record(key, title, code, None, totals)
            record['funding'], record['seats'] = 'budget', total
            records.append(record)
    if len(records) != {'bachelor': 4, 'specialist': 3}[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    if (sum(record['admission_totals']['budget_total'] for record in records),
            sum(record['admission_totals']['paid_total'] for record in records)) != RGH_PU_TOTALS[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['rghpu-places-2026-v1'] = rghpu_places_2026


GITIS_LEVELS = {'bachelor': '03', 'specialist': '05'}
GITIS_EXPECTED = {'bachelor': (8, 57, 38), 'specialist': (31, 168, 217)}


def gitis_places_2026(doc, review):
    """GITIS's 2026/27 bachelor and specialist place tables.

    The full-time and extramural tables publish every faculty course with its
    budget total, main-competition, special, target and separate quota places
    and paid places. Every row reconciles. The page also publishes a summary
    that includes master's programmes and the Blagoveshchensk branch; both are
    outside the head bachelor/specialist scope and are excluded.
    """
    if review['university_id'] != 'miccedu-1717' or review['level'] not in GITIS_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест для приема на обучение на 2026/2027 учебный год' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 4:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for table_index, form in ((1, 'full-time'), (2, 'extramural')):
        for row in tables[table_index].find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if len(cells) not in (8, 9):
                continue
            code_index = next((index for index, cell in enumerate(cells)
                               if re.match(r'\d{2}\.\d{2}\.\d{2}\b', cell)), None)
            if code_index is None:
                continue
            qualification = clean(cells[code_index - 1])
            code = cells[code_index].split(' ', 1)[0]
            if code.split('.')[1] != GITIS_LEVELS[review['level']]:
                continue
            values = []
            for cell in cells[code_index + 1:code_index + 7]:
                if not re.fullmatch(r'\d{1,4}', cell):
                    raise ValueError('catalog_invalid_places')
                values.append(int(cell))
            if len(values) != 6:
                raise ValueError('catalog_source_structure_changed')
            total, general, special, target, separate, paid = values
            if total <= 0 or total != general + special + target + separate:
                raise ValueError('catalog_source_structure_changed')
            if not qualification or len(qualification) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            key = f'{code}:{qualification}:{form}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, paid_total=paid, special_quota=special,
                          separate_quota=separate, target_quota=target)
            record = _record(key, qualification, code, form, totals)
            record['funding'], record['seats'] = 'budget', total
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{qualification} · {label_text}',
                    study_form=form, funding=funding, category=category, seats=seats))
            records.append(record)
    if (len(records), sum(record['admission_totals']['budget_total'] for record in records),
            sum(record['admission_totals']['paid_total'] for record in records)) != GITIS_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['gitis-places-2026-v1'] = gitis_places_2026


VGIK_LEVELS = {'bachelor': '03', 'specialist': '05'}
VGIK_EXPECTED = {'bachelor': (2, 36, 14), 'specialist': (9, 190, 116)}
VGIK_FORMS = {'очная': 'full-time', 'заочная': 'extramural'}


def vgik_places_2026(body, review):
    """VGIK's 2026/27 bachelor and specialist admission-place appendix.

    The head-university table publishes, per programme and study form, the total
    places, the budget total split into separate, special, target, second-higher
    and main places, and paid places. Workshop profiles are aggregated to their
    published direction and form; each aggregated row must close both to its
    total and to its budget total. Branch appendices and master's, aspirantura
    and assistantship rows are out of scope.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-1723' or review['level'] not in VGIK_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    pages = [page.extract_text(extraction_mode='layout') for page in pdf.pages]
    if any(page is None for page in pages):
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(pages)
    if '2026/27 учебный год' not in text or 'Цифры приема' not in text:
        raise ValueError('catalog_campaign_mismatch')
    place_line = re.compile(r'(очно-заочная|очная|заочная)\s+((?:\d{1,4}\s+){7}\d{1,4})\s*$')
    code_line = re.compile(r'(\d{2}\.\d{2}\.\d{2})\s*(.*)')
    aggregate = {}
    titles = {}
    for page_index in (0, 1):
        lines = pages[page_index].splitlines()
        for position, line in enumerate(lines):
            match = place_line.search(line)
            if not match:
                continue
            form_text = match.group(1)
            values = [int(value) for value in match.group(2).split()]
            if len(values) != 8:
                raise ValueError('catalog_source_structure_changed')
            code = None
            source_line = None
            for offset in range(4):
                if position - offset < 0:
                    break
                found = code_line.search(lines[position - offset][:60])
                if found:
                    code = found.group(1)
                    source_line = position - offset
                    break
            if code is None or code.split('.')[1] not in VGIK_LEVELS.values():
                continue
            title = code_line.search(lines[source_line][:60]).group(2).split('  ')[0].strip()
            extra = lines[position][:45].strip()
            if position != source_line and extra and not code_line.search(lines[position][:60]):
                title = f'{title} {extra}'
            title = clean(title)
            if not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            form = VGIK_FORMS.get(form_text)
            if form is None or code.split('.')[1] != VGIK_LEVELS[review['level']]:
                continue
            key = (code, form)
            if key in aggregate:
                if titles[key] != title:
                    raise ValueError('catalog_program_identity_ambiguous')
                aggregate[key] = [left + right for left, right in zip(aggregate[key], values)]
            else:
                aggregate[key] = values
                titles[key] = title
    records = []
    for (code, form), values in aggregate.items():
        total, budget, separate, special, target, second, main, paid = values
        if total <= 0 or total != budget + paid:
            raise ValueError('catalog_source_structure_changed')
        if budget != separate + special + target + second + main:
            raise ValueError('catalog_source_structure_changed')
        title = titles[(code, form)]
        key = f'{code}:{title}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        record['funding'], record['seats'] = 'budget', budget
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
        for category, label_text, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('second-higher', 'второе высшее', 'budget', second),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if (len(records), sum(record['admission_totals']['budget_total'] for record in records),
            sum(record['admission_totals']['paid_total'] for record in records)) != VGIK_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['vgik-places-2026-v1'] = vgik_places_2026


MOSCONSV_LEVELS = {'specialist': '05'}
MOSCONSV_EXPECTED = {'specialist': (5, 224, 72)}


def mosconsv_places_2026(doc, review):
    """Moscow Conservatory's 2026 specialist place plan.

    The official page publishes one row per competition group with the total,
    the KCP total split into main, target, special and separate places, the
    additional Government-quota places for foreign citizens and paid places.
    Every row closes to its total. The additional foreign-citizen quota lies
    outside the KCP and stays out of the budget total and competition groups;
    all programmes are full-time.
    """
    if review['university_id'] != 'miccedu-1647' or review['level'] not in MOSCONSV_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест для приёма' not in page_text or 'Высшее образование - Специалитет' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 8:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[0].find_all('tr')
    if len(rows) != 8:
        raise ValueError('catalog_source_structure_changed')
    header = [clean(cell.get_text(' ', strip=True)) for cell in rows[0].find_all(['th', 'td'])]
    if (len(header) != 8 or 'Контрольные цифры приема (КЦП)' not in header[5]
            or 'С оплатой обучения' not in header[7]):
        raise ValueError('catalog_source_structure_changed')

    def number(value):
        value = clean(value)
        if value in ('-', '—', '–'):
            return 0
        if not re.fullmatch(r'\d{1,4}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    records = []
    for row in rows[1:]:
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) in (1, 7):
            continue
        if len(cells) != 13:
            raise ValueError('catalog_source_structure_changed')
        label = cells[2]
        match = re.match(r'(\d{2}\.\d{2}\.\d{2})\s+(.+)', label)
        if not match:
            raise ValueError('catalog_source_structure_changed')
        code, title = match.group(1), clean(match.group(2))
        if code.split('.')[1] != MOSCONSV_LEVELS[review['level']]:
            raise ValueError('catalog_source_structure_changed')
        form = cells[3]
        if form != 'очная':
            raise ValueError('catalog_source_structure_changed')
        total, kcp, main, target, special, separate, add_main, add_foreign, paid = (
            number(value) for value in cells[4:13])
        if total <= 0 or total != kcp + add_main + add_foreign + paid:
            raise ValueError('catalog_source_structure_changed')
        if kcp <= 0 or kcp != main + target + special + separate:
            raise ValueError('catalog_source_structure_changed')
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        key = f'{code}:{title}:full-time'
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=kcp, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, 'full-time', totals)
        record['funding'], record['seats'] = 'budget', kcp
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
        for category, label_text, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('target-quota', 'целевая квота', 'budget', target),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:full-time:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form='full-time', funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label_text}', study_form='full-time',
                funding=funding, category=category, seats=seats))
        records.append(record)
    if (len(records), sum(record['admission_totals']['budget_total'] for record in records),
            sum(record['admission_totals']['paid_total'] for record in records)) != MOSCONSV_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['mosconsv-places-2026-v1'] = mosconsv_places_2026


SMTU_LEVELS = {'bachelor': '03', 'specialist': '05'}
SMTU_EXPECTED = {'bachelor': (22, 1072, 604), 'specialist': (4, 300, 68)}


def smtu_places_2026(doc, review):
    """SPbGMTU's 2026 bachelor and specialist place tables.

    The full-time and part-time tables publish the total budget places split
    into main, special, separate and target quotas plus paid places; the
    extramural table publishes only paid places. Every row closes to its total.
    The published "Базовое высшее образование" rows keep their official 03/05
    code level. Rows with no budget places are published as paid-only.
    """
    if review['university_id'] != 'miccedu-239' or review['level'] not in SMTU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'КЦП (бакалавриат и специалитет)' not in page_text or 'Контрольные цифры приёма' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 3:
        raise ValueError('catalog_source_structure_changed')

    def number(value):
        value = clean(value)
        if value in ('-', '—', '–'):
            return None
        if not re.fullmatch(r'\d{1,4}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    records = []
    for table_index, form in ((0, 'full-time'), (1, 'part-time'), (2, 'extramural')):
        for row in tables[table_index].find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
            if not cells or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0]):
                continue
            if len(cells) == 10:
                code, title, _, _, total_text, main_text, special_text, separate_text, target_text, paid_text = cells
            elif len(cells) == 6:
                code, title, _, _, total_text, paid_text = cells
                main_text = special_text = separate_text = target_text = '—'
            else:
                raise ValueError('catalog_source_structure_changed')
            if code.split('.')[1] != SMTU_LEVELS[review['level']]:
                continue
            title = clean(title)
            if not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            total = number(total_text)
            paid = number(paid_text)
            totals = {}
            budget_total = None
            if total is not None:
                main, special, separate, target = (number(value) or 0 for value in
                                                   (main_text, special_text, separate_text, target_text))
                budget_total = main + special + separate + target
                if total <= 0 or total != budget_total:
                    raise ValueError('catalog_source_structure_changed')
                totals.update(budget_total=total, special_quota=special,
                              separate_quota=separate, target_quota=target)
            if paid is not None:
                totals['paid_total'] = paid
            if not totals:
                raise ValueError('catalog_incomplete_document')
            key = f'{code}:{title}:{form}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            record = _record(key, title, code, form, totals)
            if budget_total:
                record['funding'], record['seats'] = 'budget', budget_total
            elif paid:
                record['funding'], record['seats'] = 'paid', paid
            else:
                raise ValueError('catalog_incomplete_document')
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', main if total is not None else 0),
                    ('special-quota', 'особая квота', 'budget', special if total is not None else 0),
                    ('separate-quota', 'отдельная квота', 'budget', separate if total is not None else 0),
                    ('target-quota', 'целевая квота', 'budget', target if total is not None else 0),
                    ('general', 'платные места', 'paid', paid or 0)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if (len(records), sum((record['admission_totals'].get('budget_total') or 0)
                          for record in records),
            sum((record['admission_totals'].get('paid_total') or 0)
                for record in records)) != SMTU_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['smtu-places-2026-v1'] = smtu_places_2026


SPBGUGA_LEVELS = {'bachelor': '03', 'specialist': '05'}
SPBGUGA_TITLES = {
    '25.05.05': 'Эксплуатация воздушных судов и организация воздушного движения',
    '23.03.01': 'Технология транспортных процессов',
    '25.03.01': 'Техническая эксплуатация летательных аппаратов и двигателей',
    '25.03.03': 'Аэронавигация',
    '25.03.04': 'Эксплуатация аэропортов и обеспечение полетов воздушных судов',
    '43.03.01': 'Сервис',
}
SPBGUGA_EXPECTED = {'bachelor': (5, 17, 227, 0), 'specialist': (1, 4, 240, 0)}


def spbguga_places_2026(body, review):
    """SPbGUGA's 2026/27 full-time budget place appendix with quotas.

    The official appendix publishes, for every specialty, the full-time budget
    total split into special, target, separate and main-competition places. The
    published specialty totals are authoritative; profile rows are not merged
    into them. Extramural budget places and paid places are published in
    separate documents and stay out of this review.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-1735' or review['level'] not in SPBGUGA_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    pages = [page.extract_text(extraction_mode='layout') for page in pdf.pages]
    if any(page is None for page in pages):
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(pages)
    if '2026/2027 учебный год' not in text or 'особой, целевой и отдельной квот' not in text:
        raise ValueError('catalog_campaign_mismatch')
    total_line = re.compile(r'Всего\s+по\s+специальности\s+(\d{2}\.\d{2}\.\d{2}):\s+'
                            r'(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})')
    records = []
    for page in pages:
        for line in page.splitlines():
            match = total_line.search(line)
            if not match:
                continue
            code = match.group(1)
            total, special, target, separate, main = (int(value) for value in match.groups()[1:])
            if total == 0:
                continue
            title = SPBGUGA_TITLES.get(code)
            if title is None or code.split('.')[1] != SPBGUGA_LEVELS[review['level']]:
                continue
            if total != special + target + separate + main:
                raise ValueError('catalog_source_structure_changed')
            key = f'{code}:{title}:full-time'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, special_quota=special,
                          separate_quota=separate, target_quota=target)
            record = _record(key, title, code, 'full-time', totals)
            record['funding'], record['seats'] = 'budget', total
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, seats in (
                    ('general', 'основные бюджетные места', main),
                    ('special-quota', 'особая квота', special),
                    ('target-quota', 'целевая квота', target),
                    ('separate-quota', 'отдельная квота', separate)):
                if seats == 0:
                    continue
                official_id = f'{code}:full-time:budget:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form='full-time', funding='budget', category=category),
                    official_id=official_id, title=f'{title} · {label_text}',
                    study_form='full-time', funding='budget', category=category, seats=seats))
            records.append(record)
    if (len(records), sum(len(record['groups']) for record in records),
            sum(record['admission_totals']['budget_total'] for record in records),
            sum(record['admission_totals'].get('paid_total') or 0 for record in records)) != SPBGUGA_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['spbguga-places-2026-v1'] = spbguga_places_2026


def spbftu_places_2026(doc, review):
    """St Petersburg Forestry University's 2026 bachelor place plan.

    The official plan publishes, per programme and study form, the budget total
    split into main, separate, special and target quotas plus paid places. Every
    row closes to its total. Part-time places are published as paid-only, and
    the master's rows are out of scope. All rows are bachelor programmes.
    """
    if review['university_id'] != 'miccedu-232':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'План приема 2026' not in page_text or 'Количество мест для приема' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    table = doc.find('table')
    if table is None:
        raise ValueError('catalog_source_structure_changed')
    rows = table.find_all('tr')
    if len(rows) != 64:
        raise ValueError('catalog_source_structure_changed')

    def number(value):
        value = clean(value)
        if value in ('', '-', '—', '–'):
            return 0
        if not re.fullmatch(r'\d{1,4}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    records = []
    for row in rows:
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) != 16 or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0]):
            continue
        code, title, level = cells[0], cells[1], cells[2]
        if level != 'Бакалавриат' or not title or len(title) > 300:
            continue
        values = [
            [number(value) for value in cells[3:9]],
            [number(value) for value in cells[9:15]],
        ]
        for form, (budget, general, separate, special, target, paid) in zip(
                ('full-time', 'extramural'), values):
            if budget == 0 and paid == 0:
                continue
            if budget and budget != general + separate + special + target:
                raise ValueError('catalog_source_structure_changed')
            key = f'{code}:{title}:{form}'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = {}
            if budget:
                totals.update(budget_total=budget, special_quota=special,
                              separate_quota=separate, target_quota=target)
            if paid:
                totals['paid_total'] = paid
            record = _record(key, title, code, form, totals)
            if budget:
                record['funding'], record['seats'] = 'budget', budget
            else:
                record['funding'], record['seats'] = 'paid', paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
        if number(cells[15]) > 0:
            paid = number(cells[15])
            key = f'{code}:{title}:part-time'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            record = _record(key, title, code, 'part-time', dict(paid_total=paid))
            record['funding'], record['seats'] = 'paid', paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            official_id = f'{code}:part-time:paid:general:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form='part-time', funding='paid', category='general'),
                official_id=official_id, title=f'{title} · платные места', study_form='part-time',
                funding='paid', category='general', seats=paid))
            records.append(record)
    if (len(records), sum(len(record['groups']) for record in records),
            sum(record['admission_totals'].get('budget_total') or 0 for record in records),
            sum(record['admission_totals'].get('paid_total') or 0 for record in records)) != (65, 189, 1018, 1429):
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['spbftu-places-2026-v1'] = spbftu_places_2026


SPBGUVM_TITLES = {
    '06.03.01': 'Биология',
    '35.03.08': 'Водные биоресурсы и аквакультура',
    '36.03.01': 'Ветеринарно-санитарная экспертиза',
    '36.05.01': 'Ветеринария',
}
SPBGUVM_EXPECTED = {'bachelor': (5, 18, 105, 190), 'specialist': (3, 15, 440, 800)}


def spbguvm_places_2026(body, review):
    """SPbGUVM's 2026/27 bachelor and specialist place plan.

    The official PDF publishes, per programme and study form, the budget total
    split into special, separate, target and main places, and the paid total.
    Wrapped programme names are tied to the last published code; the two
    unlabelled full-time paid lines of Veterinary Medicine are summed into its
    paid total. Master's rows are out of scope.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-1714' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 1:
        raise ValueError('catalog_source_structure_changed')
    text = pdf.pages[0].extract_text(extraction_mode='layout')
    if text is None or '2026/27 учебном году' not in text or 'Контрольные цифры приема' not in text:
        raise ValueError('catalog_campaign_mismatch')
    place_line = re.compile(r'(очно-заочная|очно-|очная|заочная)\s+'
                            r'((?:\d{1,4}|-)(?:\s+(?:\d{1,4}|-)){5})\s*$')
    code_line = re.compile(r'^\s*(\d{2}\.\d{2}\.\d{2})\b')
    forms = {'очная': 'full-time', 'заочная': 'extramural',
             'очно-': 'part-time', 'очно-заочная': 'part-time'}
    aggregate = {}
    code = None
    for line in text.splitlines():
        found = code_line.match(line)
        if found:
            code = found.group(1)
        match = place_line.search(line)
        if not match or code is None:
            continue
        form = forms[match.group(1)]
        values = [0 if token == '-' else int(token) for token in match.group(2).split()]
        if code.split('.')[1] not in ('03', '05'):
            continue
        key = (code, form)
        if key in aggregate:
            aggregate[key] = [left + right for left, right in zip(aggregate[key], values)]
        else:
            aggregate[key] = values
    records = []
    for (code, form), values in aggregate.items():
        budget, special, separate, target, main, paid = values
        title = SPBGUVM_TITLES.get(code)
        if title is None or code.split('.')[1] != {'bachelor': '03', 'specialist': '05'}[review['level']]:
            continue
        if budget and budget != special + separate + target + main:
            raise ValueError('catalog_source_structure_changed')
        if budget == 0 and paid == 0:
            continue
        key = f'{code}:{title}:{form}'
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = {}
        if budget:
            totals.update(budget_total=budget, special_quota=special,
                          separate_quota=separate, target_quota=target)
        if paid:
            totals['paid_total'] = paid
        record = _record(key, title, code, form, totals)
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
        for category, label_text, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if (len(records), sum(len(record['groups']) for record in records),
            sum((record['admission_totals'].get('budget_total') or 0) for record in records),
            sum((record['admission_totals'].get('paid_total') or 0) for record in records)) != SPBGUVM_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['spbguvm-places-2026-v1'] = spbguvm_places_2026


GIKIT_LEVELS = {'bachelor': '03', 'specialist': '05'}
GIKIT_EXPECTED = {'bachelor': (14, 41, 87, 269), 'specialist': (12, 49, 99, 184)}


def gikit_places_2026(doc, review):
    """SPbGIKiT's 2026 bachelor and specialist admission plan.

    The page publishes full-time places with special, separate, target and
    second-higher quotas plus paid places, and part-time/extramural places with
    budget and paid totals only. Main-competition places are the exact remainder
    of the published total. The 55.05.01 profile rows inherit their published
    parent code. Master's, aspirantura and assistantship rows are out of scope.
    """
    if review['university_id'] != 'miccedu-1738' or review['level'] not in GIKIT_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'План приема' not in page_text or 'ПРОГРАММЫ БАКАЛАВРИАТА' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    code_line = re.compile(r'(\d{2}\.\d{2}\.\d{2})\s*(.*)')
    forms = {'ОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'full-time',
             'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'part-time',
             'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'extramural'}

    def number(value):
        value = clean(value)
        if value in ('', '-', '—', '–'):
            return 0
        if not re.fullmatch(r'\d{1,4}', value):
            raise ValueError('catalog_invalid_places')
        return int(value)

    records = []
    for table in doc.find_all('table'):
        heading = table.find_previous('h2')
        heading_text = clean(heading.get_text(' ', strip=True)) if heading else ''
        if heading_text not in forms:
            continue
        form = forms[heading_text]
        current_code = current_title = None
        for row in table.find_all('tr'):
            cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['td', 'th'])]
            if form == 'full-time':
                if len(cells) == 1:
                    if cells[0].startswith('ПРОГРАММЫ'):
                        current_code = current_title = None
                    continue
                if len(cells) != 7:
                    continue
                name = cells[0]
                match = code_line.match(name)
                if match:
                    code = match.group(1)
                    title = re.sub(r'\s*Программа:\s*$', '', match.group(2).strip())
                    if not any(cells[1:7]):
                        current_code, current_title = code, title
                        continue
                    current_code, current_title = code, title
                else:
                    if current_code is None:
                        continue
                    code = current_code
                    title = f'{current_title} — {name}'
                values = [number(value) for value in cells[1:7]]
                total, special, separate, target, second, paid = values
                main = total - special - separate - target - second
                if total and main < 0:
                    raise ValueError('catalog_source_structure_changed')
            else:
                if len(cells) != 3:
                    continue
                match = code_line.match(cells[0])
                if not match:
                    continue
                code = match.group(1)
                title = re.sub(r'\s*Программа:\s*$', '', match.group(2).strip())
                total = number(cells[1])
                paid_cell = clean(cells[2])
                paid = sum(int(value) for value in re.findall(r'\d+', paid_cell)) if paid_cell else 0
                special = separate = target = second = 0
                main = total
            if code.split('.')[1] != GIKIT_LEVELS[review['level']]:
                continue
            if not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            key = f'{code}:{title}:{form}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = {}
            if total:
                totals.update(budget_total=total, special_quota=special,
                              separate_quota=separate, target_quota=target)
            if paid:
                totals['paid_total'] = paid
            if not totals:
                raise ValueError('catalog_incomplete_document')
            record = _record(key, title, code, form, totals)
            if total:
                record['funding'], record['seats'] = 'budget', total
            else:
                record['funding'], record['seats'] = 'paid', paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', main),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('second-higher', 'второе высшее', 'budget', second),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
    if (len(records), sum(len(record['groups']) for record in records),
            sum((record['admission_totals'].get('budget_total') or 0) for record in records),
            sum((record['admission_totals'].get('paid_total') or 0) for record in records)) != GIKIT_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['gikit-places-2026-v1'] = gikit_places_2026


UUST_LEVELS = {'bachelor': '03', 'specialist': '05'}
UUST_EXPECTED = {'bachelor': (183, 505, 2777, 3230), 'specialist': (39, 99, 443, 580)}


def uust_places_2026(doc, review):
    """Ufa University's 2026 bachelor and specialist place table.

    The head-university table publishes, per competition group and study form,
    main-competition, separate, special and target budget places plus paid
    places. Every row is a distinct competition group; rows without budget
    places are published as paid-only. Branch tables and master's rows are out
    of scope.
    """
    if review['university_id'] != 'miccedu-666669204' or review['level'] not in UUST_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    page_text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in page_text or 'Бюджет: общий конкурс' not in page_text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 7:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0]
    rows = table.find_all('tr')
    if len(rows) != 224:
        raise ValueError('catalog_source_structure_changed')
    header = [clean(cell.get_text(' ', strip=True)) for cell in rows[0].find_all(['th', 'td'])]
    if len(header) != 9 or header[4] != 'Бюджет: общий конкурс' or header[8] != 'Платное обучение':
        raise ValueError('catalog_source_structure_changed')
    forms = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}
    records = []
    for row in rows[1:]:
        cells = [clean(cell.get_text(' ', strip=True)) for cell in row.find_all(['th', 'td'])]
        if len(cells) != 9 or not re.match(r'\d{2}\.\d{2}\.\d{2}\b', cells[0]):
            continue
        code = cells[0].split(' ', 1)[0]
        if code.split('.')[1] != UUST_LEVELS[review['level']]:
            continue
        title = cells[1]
        form = forms.get(cells[3])
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        values = []
        for value in cells[4:9]:
            if value == '':
                values.append(0)
            elif re.fullmatch(r'\d{1,4}', value):
                values.append(int(value))
            else:
                raise ValueError('catalog_invalid_places')
        main, separate, special, target, paid = values
        if not any(values):
            continue
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        key = f'{code}:{title}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        budget = main + separate + special + target
        totals = {}
        if budget:
            totals.update(budget_total=budget, special_quota=special,
                          separate_quota=separate, target_quota=target)
        if paid:
            totals['paid_total'] = paid
        record = _record(key, title, code, form, totals)
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
        for category, label_text, funding, seats in (
                ('general', 'основные бюджетные места', 'budget', main),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('special-quota', 'особая квота', 'budget', special),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if seats == 0:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'], official_id,
                                        study_form=form, funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                funding=funding, category=category, seats=seats))
        records.append(record)
    if (len(records), sum(len(record['groups']) for record in records),
            sum((record['admission_totals'].get('budget_total') or 0) for record in records),
            sum((record['admission_totals'].get('paid_total') or 0) for record in records)) != UUST_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['uust-places-2026-v1'] = uust_places_2026


ASU_LEVELS = {'bachelor': '03', 'specialist': '05'}
ASU_FORMS = {'full-time', 'extramural', 'part-time'}
ASU_EXPECTED = {
    ('bachelor', 'full-time'): (52, 219, 1186, 876),
    ('specialist', 'full-time'): (8, 31, 126, 227),
    ('bachelor', 'extramural'): (25, 89, 370, 451),
    ('specialist', 'extramural'): (7, 10, 29, 205),
    ('bachelor', 'part-time'): (2, 2, 0, 22),
}


def asu_places_2026(body, review):
    """Altai State University's 2026 bachelor and specialist place plans.

    Each official form-specific PDF publishes, per programme, the total budget
    places, main places net of quotas, separate, special and target quotas and
    paid places. Wrapped programme names are joined to the next numeric row;
    every row closes to its total. Master's rows are out of scope.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-4' or review['level'] not in ASU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    form = review.get('study_form')
    if form not in ASU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted:
        raise ValueError('catalog_source_structure_changed')
    lines = []
    for page in pdf.pages:
        text = page.extract_text()
        if text is None:
            raise ValueError('catalog_source_structure_changed')
        lines.extend(text.splitlines())
    code_line = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\b(.*)')
    records = []
    code = None
    title_parts = None
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        numeric = (len(parts) >= 8 and all(part.isdigit() for part in parts[:6])
                   and parts[6].isdigit() and (parts[-1].isdigit() or parts[-1] == '-'))
        if numeric and code is not None:
            total, main, separate, special, target, paid = (int(part) for part in parts[:6])
            title = clean(' '.join(title_parts))
            if total != main + separate + special + target:
                raise ValueError('catalog_source_structure_changed')
            if code.split('.')[1] != ASU_LEVELS[review['level']]:
                code = title_parts = None
                continue
            if not title or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            key = f'{code}:{title}:{form}'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = {}
            if total:
                totals.update(budget_total=total, special_quota=special,
                              separate_quota=separate, target_quota=target)
            if paid:
                totals['paid_total'] = paid
            if not totals:
                code = title_parts = None
                continue
            record = _record(key, title, code, form, totals)
            if total:
                record['funding'], record['seats'] = 'budget', total
            else:
                record['funding'], record['seats'] = 'paid', paid
            campaign = campaign_id(review['university_id'], review['year'], review['level'])
            token = hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]
            for category, label_text, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', main),
                    ('separate-quota', 'отдельная квота', 'budget', separate),
                    ('special-quota', 'особая квота', 'budget', special),
                    ('target-quota', 'целевая квота', 'budget', target),
                    ('general', 'платные места', 'paid', paid)):
                if seats == 0:
                    continue
                official_id = f'{code}:{form}:{funding}:{category}:{token}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'], official_id,
                                            study_form=form, funding=funding, category=category),
                    official_id=official_id, title=f'{title} · {label_text}', study_form=form,
                    funding=funding, category=category, seats=seats))
            records.append(record)
            code = title_parts = None
            continue
        found = code_line.match(stripped)
        if found:
            code = found.group(1)
            title_parts = [found.group(2).strip()]
            continue
        if code is not None:
            title_parts.append(stripped)
    expected = ASU_EXPECTED.get((review['level'], form))
    if expected is None:
        raise ValueError('catalog_incomplete_document')
    if (len(records), sum(len(record['groups']) for record in records),
            sum((record['admission_totals'].get('budget_total') or 0) for record in records),
            sum((record['admission_totals'].get('paid_total') or 0) for record in records)) != expected:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['asu-places-2026-v1'] = asu_places_2026


UTMN_LEVELS = {'bachelor': '03', 'specialist': '05'}
UTMN_EXPECTED = {'bachelor': (48, 1397, 1875), 'specialist': (5, 194, 186)}


def utmn_bvo_2026(body, review):
    """Tyumen State University's 2026 basic higher education place plan.

    The official plan publishes one aggregate row per programme with total,
    special, separate, target, main and paid places. Only rows with a complete,
    closing 6- or 7-column numeric line are published; paid-only/foreign rows
    with fewer values and the separate SAS institute table remain unconfirmed.
    The plan does not state a study form, so no competition groups are invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-302' or review['level'] not in UTMN_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 5:
        raise ValueError('catalog_source_structure_changed')
    pages = [page.extract_text() for page in pdf.pages]
    if any(text is None for text in pages):
        raise ValueError('catalog_source_structure_changed')
    code_line = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s*(.*)')
    duration = r'\d{1,2}\s*(?:год|года|лет)(?:\s+\d{1,2}\s*(?:месяц(?:ев|а)?|мес\.?))?'
    place_line = re.compile(r'^(.*?)\s*(' + duration + r'[^\d]*?)\s+'
                            r'((?:\d{1,4}|-)(?:\s+(?:\d{1,4}|-)){5,6})\s*$')
    records = []
    seen = set()
    code = None
    title_parts = None
    for page in pages[:4]:
        for line in page.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('Целевая квота'):
                continue
            found = code_line.match(stripped)
            if found:
                code = found.group(1)
                title_parts = [found.group(2).strip()]
                match = place_line.match(found.group(2).strip())
                if match:
                    values = [0 if token == '-' else int(token) for token in match.group(3).split()]
                    if len(values) == 6:
                        total, special, separate, main, paid, all_places = values
                        target = 0
                    else:
                        total, special, separate, target, main, paid, all_places = values
                    if code.split('.')[1] == UTMN_LEVELS[review['level']] and not values[0] == 0:
                        if total != special + separate + target + main:
                            raise ValueError('catalog_source_structure_changed')
                        title = clean(match.group(1))
                        if title and len(title) <= 300:
                            key = f'{code}:{title}'
                            if key not in seen:
                                seen.add(key)
                                records.append((key, title, code,
                                                dict(budget_total=total, special_quota=special,
                                                     separate_quota=separate, target_quota=target,
                                                     paid_total=paid)))
                    code = title_parts = None
                continue
            match = place_line.match(stripped)
            if match and code:
                values = [0 if token == '-' else int(token) for token in match.group(3).split()]
                if len(values) == 6:
                    total, special, separate, main, paid, all_places = values
                    target = 0
                else:
                    total, special, separate, target, main, paid, all_places = values
                if code.split('.')[1] == UTMN_LEVELS[review['level']] and total != 0:
                    if total != special + separate + target + main:
                        raise ValueError('catalog_source_structure_changed')
                    title = clean(' '.join(title_parts + [match.group(1)]))
                    if title and len(title) <= 300:
                        key = f'{code}:{title}'
                        if key not in seen:
                            seen.add(key)
                            records.append((key, title, code,
                                            dict(budget_total=total, special_quota=special,
                                                 separate_quota=separate, target_quota=target,
                                                 paid_total=paid)))
                code = title_parts = None
                continue
            if code:
                title_parts.append(stripped)
    output = []
    for key, title, code, totals in records:
        output.append(_record(key, title, code, None, totals))
        output[-1]['funding'], output[-1]['seats'] = 'budget', totals['budget_total']
    if (len(output), sum(record['admission_totals']['budget_total'] for record in output),
            sum(record['admission_totals']['paid_total'] for record in output)) != UTMN_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return output


PDF_EXTRACTORS['utmn-bvo-2026-v1'] = utmn_bvo_2026


BSU_LEVELS = {'bachelor': '03', 'specialist': '05'}
BSU_EXPECTED = {'bachelor': (17, 593), 'specialist': (8, 353)}


def bsu_kcp_2026(body, review):
    """Belgorod State University's 2026 budget place appendix with quotas.

    The official appendix publishes total, general, special, separate and target
    places. Only rows with a complete same-line title and five closing columns
    are published; wrapped titles, grouped codes and customer-detail rows remain
    unconfirmed. The study form is not stated on these rows, so no competition
    groups are invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-17' or review['level'] not in BSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 11:
        raise ValueError('catalog_source_structure_changed')
    place_line = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+?)\s+'
                            r'(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})\s+(\d{1,4})(?:\s|$)')
    records = []
    for page in pdf.pages:
        text = page.extract_text(extraction_mode='layout')
        if text is None:
            raise ValueError('catalog_source_structure_changed')
        for line in text.splitlines():
            match = place_line.match(line.strip())
            if not match:
                continue
            code = match.group(1)
            if code.split('.')[1] != BSU_LEVELS[review['level']]:
                continue
            title = clean(match.group(2))
            values = [int(match.group(index)) for index in range(3, 8)]
            total, general, special, separate, target = values
            if total != general + special + separate + target:
                continue
            if not title or len(title) > 300 or title.endswith('-') or title.endswith('...'):
                continue
            if re.search(r'\s(и|в|на|по|с|для|или)$', title):
                continue
            key = f'{code}:{title}'
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=total, special_quota=special,
                          separate_quota=separate, target_quota=target)
            record = _record(key, title, code, None, totals)
            record['funding'], record['seats'] = 'budget', total
            records.append(record)
    if (len(records), sum(record['admission_totals']['budget_total'] for record in records)) != BSU_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['bsu-kcp-2026-v1'] = bsu_kcp_2026


VSU_LEVELS = {'bachelor': '03', 'specialist': '05'}
VSU_EXPECTED = {'bachelor': (45, 1443), 'specialist': (10, 169)}


def vsu_kcp_2026(body, review):
    """Voronezh State University's 2026 full-time budget place plan.

    The official KCP plan publishes one budget total per programme in the
    full-time column. Titles are reconstructed from adjacent fragments and
    wrapped lines. The document does not publish a separate quota split on these
    rows, so no competition group is invented; extramural and paid places are
    out of scope.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-45' or review['level'] not in VSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 6:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for page in pdf.pages:
        fragments = []

        def visitor(text, cm, tm, font_dict, font_size):
            if text.strip():
                fragments.append((round(tm[5], 1), round(tm[4], 1), text.strip()))

        page.extract_text(visitor_text=visitor)
        lines = {}
        for y, x, text in fragments:
            lines.setdefault(y, []).append((x, text))
        ordered = sorted(lines, reverse=True)
        left_parts = []
        index = 0
        while index < len(ordered):
            row = sorted(lines[ordered[index]])
            code_text = None
            number = None
            for x, text in row:
                if 170 <= x <= 190 and re.match(r'\d{2}\.\d{2}\.\d{2}\b', text):
                    code_text = text
                if 480 <= x <= 500 and re.fullmatch(r'\d{1,4}', text):
                    number = int(text)
            if not code_text or number is None:
                left = [text for x, text in row if x < 170]
                if left and not any(480 <= x <= 500 and re.fullmatch(r'\d{1,4}', text)
                                    for x, text in row):
                    left_parts.extend(left)
                index += 1
                continue
            faculty = clean(' '.join(left_parts))
            left_parts = []
            code = code_text[:8]
            name_parts = [code_text[8:].strip()]
            for x, text in row:
                if 190 < x < 480:
                    name_parts.append(text)
            next_index = index + 1
            while next_index < len(ordered):
                next_row = sorted(lines[ordered[next_index]])
                if any(170 <= x <= 190 and re.match(r'\d{2}\.\d{2}\.\d{2}\b', text)
                       for x, text in next_row):
                    break
                if any(480 <= x <= 500 and re.fullmatch(r'\d{1,4}', text)
                       for x, text in next_row):
                    break
                added = False
                for x, text in next_row:
                    if 170 <= x < 480:
                        name_parts.append(text)
                        added = True
                if not added:
                    break
                next_index += 1
            title = clean(' '.join(name_parts))
            index = next_index
            if code.split('.')[1] != VSU_LEVELS[review['level']]:
                continue
            if not title or len(title) > 300 or number <= 0:
                continue
            key_base = f'{code}:{title}:{faculty}:full-time'
            key = key_base
            suffix = 2
            while any(record['source_key'] == key for record in records):
                key = f'{key_base} #{suffix}'
                suffix += 1
            if len(key) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            record = _record(key, title, code, 'full-time', dict(budget_total=number))
            record['funding'], record['seats'] = 'budget', number
            records.append(record)
    if (len(records), sum(record['admission_totals']['budget_total'] for record in records)) != VSU_EXPECTED[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['vsu-kcp-2026-v1'] = vsu_kcp_2026


NSTU_FORMS = {'Очная форма обучения': 'full-time',
              'Заочная форма обучения': 'extramural',
              'Вечерняя форма обучения (очно-заочная)': 'part-time'}
NSTU_LEVELS = {'bachelor': '03', 'specialist': '05'}
NSTU_EXPECTED = {
    ('bachelor', 'full-time'): (50, 1942, 2851, 346),
    ('specialist', 'full-time'): (5, 149, 152, 26),
    ('bachelor', 'extramural'): (11, 153, 395, 64),
    ('bachelor', 'part-time'): (3, 8, 60, 6),
    ('specialist', 'part-time'): (1, 0, 20, 2),
}


def nstu_plan_2026(doc, review):
    """Novosibirsk State Technical University's official 2026 admission plan.

    The page publishes three study-form blocks. Each row is one competition
    group with budget, special, separate, target and contract places; a blank
    cell means the group has no places of that kind. Rows are grouped into one
    programme per code, direction and form, and each row becomes a competition
    group. Faculty subtotal rows are not programmes and stay out. The form
    block totals reconcile with the published page header.
    """
    if review['university_id'] != 'miccedu-177' or review['level'] not in NSTU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in set(NSTU_FORMS.values()):
        raise ValueError('catalog_university_scope_mismatch')
    expected = NSTU_EXPECTED.get((review['level'], form))
    if expected is None:
        raise ValueError('catalog_university_scope_mismatch')
    main = doc.select_one('main.page-content')
    title_node = doc.find('h1')
    if main is None or title_node is None or 'План набора' not in clean(title_node.get_text(' ', strip=True)):
        raise ValueError('catalog_source_structure_changed')
    if 'Приемная кампания 2026' not in clean(doc.get_text(' ', strip=True)):
        raise ValueError('catalog_campaign_mismatch')
    headings = [node for node in main.select('div.h3')
                if clean(node.get_text(' ', strip=True)) in NSTU_FORMS]
    matches = [node for node in headings
               if NSTU_FORMS[clean(node.get_text(' ', strip=True))] == form]
    if len(matches) != 1:
        raise ValueError('catalog_source_structure_changed')
    rows = []
    for sibling in matches[0].find_next_siblings():
        if (sibling.name == 'div' and 'h3' in (sibling.get('class') or [])
                and clean(sibling.get_text(' ', strip=True)) in NSTU_FORMS):
            break
        rows.extend(sibling.select('div.enrollment-plan__table-row.display-card'))
    if not rows:
        raise ValueError('catalog_incomplete_document')
    programmes = {}
    for row in rows:
        cells = row.select(':scope > .enrollee-plan__table-cell')
        if len(cells) < 8:
            continue
        code_node = cells[0].select_one('.enrollee-plan__table-cell-code')
        name_node = cells[0].select_one('.enrollee-plan__table-cell-direction')
        if not code_node or not name_node:
            continue
        code = clean(code_node.get_text(' ', strip=True))
        if (not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code)
                or code.split('.')[1] != NSTU_LEVELS[review['level']]):
            continue
        title = clean(name_node.get_text(' ', strip=True))
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        numbers = {}
        for name, cell in zip(('budget_total', 'special_quota', 'separate_quota',
                               'target_quota', 'paid_total'), cells[1:6]):
            match = re.search(r':\s*(\d+)\s*(?:заказчики)?$',
                              clean(cell.get_text(' ', strip=True)))
            numbers[name] = int(match.group(1)) if match else None
        group = clean(cells[6].get_text(' ', strip=True)).removeprefix(
            'Конкурсная группа:').strip()
        if not group:
            raise ValueError('catalog_source_structure_changed')
        item = programmes.setdefault((code, title), {'totals': {}, 'rows': []})
        for name, value in numbers.items():
            if value is not None:
                item['totals'][name] = item['totals'].get(name, 0) + value
        item['rows'].append((group, numbers))
    records = []
    for (code, title), item in programmes.items():
        totals = {name: item['totals'].get(name) for name in
                  ('budget_total', 'paid_total', 'special_quota',
                   'separate_quota', 'target_quota')}
        budget = totals['budget_total'] or 0
        paid = totals['paid_total'] or 0
        if budget == 0 and paid == 0:
            continue
        key = f'{code}:{title}:{form}'
        if len(key) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, code, form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        seen_groups = set()
        for group, numbers in item['rows']:
            if group in seen_groups:
                raise ValueError('catalog_program_identity_ambiguous')
            seen_groups.add(group)
            general = None
            if numbers['budget_total'] is not None:
                general = numbers['budget_total'] - sum(
                    numbers[name] or 0 for name in
                    ('special_quota', 'separate_quota', 'target_quota'))
                if general < 0:
                    raise ValueError('catalog_source_structure_changed')
            for category, label, funding, seats in (
                    ('general', 'основные бюджетные места', 'budget', general),
                    ('special-quota', 'особая квота', 'budget', numbers['special_quota']),
                    ('separate-quota', 'отдельная квота', 'budget', numbers['separate_quota']),
                    ('target-quota', 'целевая квота', 'budget', numbers['target_quota']),
                    ('general', 'платные места', 'paid', numbers['paid_total'])):
                if not seats:
                    continue
                official_id = f'{code}:{form}:{group}:{funding}:{category}'
                record['groups'].append(dict(
                    id=competition_group_id(campaign, review['source_namespace'],
                                            official_id, study_form=form,
                                            funding=funding, category=category),
                    official_id=official_id,
                    title=f'{title} · {group} · {label}', study_form=form,
                    funding=funding, category=category, seats=seats))
        records.append(record)
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] or 0 for record in records),
                sum(record['admission_totals']['paid_total'] or 0 for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['nstu-plan-2026-v1'] = nstu_plan_2026


PETRSU_FORMS = {'очная форма обучения': 'full-time',
                'очно-заочная форма обучения': 'part-time',
                'заочная форма обучения': 'extramural'}
PETRSU_LEVELS = {'bachelor': '03', 'specialist': '05'}
PETRSU_EXPECTED = {
    ('bachelor', 'full-time'): (54, 1034, 398, 215),
    ('specialist', 'full-time'): (6, 270, 296, 23),
    ('bachelor', 'part-time'): (4, 20, 87, 7),
    ('bachelor', 'extramural'): (19, 145, 178, 49),
    ('specialist', 'extramural'): (1, 0, 29, 1),
}


def petrsu_kcp_2026(doc, review):
    """Petrozavodsk State University's official 2026/2027 place plan.

    The page publishes one row per bachelor/specialist programme with the total
    places including paid ones and separate general, special, target, separate
    and paid columns. Budget places are the total minus paid places. Every row
    closes to its published total and the study-form headings delimit the three
    blocks. The source was captured manually because the site's robots.txt
    denies automated access to every agent; the original bytes are pinned in
    the review.
    """
    if review['university_id'] != 'miccedu-199' or review['level'] not in PETRSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in set(PETRSU_FORMS.values()):
        raise ValueError('catalog_university_scope_mismatch')
    expected = PETRSU_EXPECTED.get((review['level'], form))
    if expected is None:
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Контрольные цифры приема' not in text or '2026/2027' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.select('div.bachelor-border-table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    records = []
    current_form = None
    for child in tables[0].find_all(recursive=False):
        heading = child.select_one('div.bachelor-border-form-of-education-inst strong')
        if heading:
            label = clean(heading.get_text(' ', strip=True)).lower()
            if label in PETRSU_FORMS:
                current_form = PETRSU_FORMS[label]
            continue
        if 'row-flex' not in (child.get('class') or []):
            continue
        cells = child.find_all(recursive=False)
        if len(cells) < 8:
            raise ValueError('catalog_source_structure_changed')
        code = clean(cells[0].get_text(' ', strip=True))
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            raise ValueError('catalog_source_structure_changed')
        if code.split('.')[1] != PETRSU_LEVELS[review['level']]:
            continue
        if current_form != form:
            continue
        title_node = cells[1].select_one('a')
        if title_node is None:
            raise ValueError('catalog_source_structure_changed')
        title = clean(title_node.get_text(' ', strip=True))
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        numbers = []
        for cell in cells[2:8]:
            match = re.search(r':\s*(\d+)', clean(cell.get_text(' ', strip=True)))
            if match is None:
                raise ValueError('catalog_source_structure_changed')
            numbers.append(int(match.group(1)))
        total, general, special, target, separate, paid = numbers
        if total != general + special + target + separate + paid:
            raise ValueError('catalog_source_structure_changed')
        budget = total - paid
        if budget != general + special + target + separate:
            raise ValueError('catalog_source_structure_changed')
        key = f'{code}:{title}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid,
                      special_quota=special, separate_quota=separate,
                      target_quota=target)
        record = _record(key, title, code, form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        campaign = campaign_id(review['university_id'], review['year'], review['level'])
        token = hashlib.sha256(title.encode('utf-8')).hexdigest()[:16]
        for category, label, funding, seats in (
                ('general', 'общий конкурс', 'budget', general),
                ('special-quota', 'особая квота', 'budget', special),
                ('separate-quota', 'отдельная квота', 'budget', separate),
                ('target-quota', 'целевая квота', 'budget', target),
                ('general', 'платные места', 'paid', paid)):
            if not seats:
                continue
            official_id = f'{code}:{form}:{funding}:{category}:{token}'
            record['groups'].append(dict(
                id=competition_group_id(campaign, review['source_namespace'],
                                        official_id, study_form=form,
                                        funding=funding, category=category),
                official_id=official_id, title=f'{title} · {label}',
                study_form=form, funding=funding, category=category, seats=seats))
        records.append(record)
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    return records


EXTRACTORS['petrsu-kcp-2026-v1'] = petrsu_kcp_2026


def _attach_place_groups(record, review, code, form, title,
                         general=0, special=0, separate=0, target=0, paid=0, foreign=0):
    campaign = campaign_id(review['university_id'], review['year'], review['level'])
    token = hashlib.sha256(title.encode('utf-8')).hexdigest()[:16]
    for category, label, funding, seats in (
            ('general', 'общий конкурс', 'budget', general),
            ('special-quota', 'особая квота', 'budget', special),
            ('separate-quota', 'отдельная квота', 'budget', separate),
            ('target-quota', 'целевая квота', 'budget', target),
            ('general', 'платные места', 'paid', paid),
            ('foreign-paid', 'иностранные граждане, платные места', 'paid', foreign)):
        if not seats:
            continue
        official_id = f'{code}:{form}:{funding}:{category}:{token}'
        record['groups'].append(dict(
            id=competition_group_id(campaign, review['source_namespace'],
                                    official_id, study_form=form,
                                    funding=funding, category=category),
            official_id=official_id, title=f'{title} · {label}',
            study_form=form, funding=funding, category=category, seats=seats))


def _places(cell):
    value = clean(cell.get_text(' ', strip=True))
    if not value or value in ('-', '–', '—'):
        return 0
    if not re.fullmatch(r'\d{1,6}', value):
        raise ValueError('catalog_invalid_places')
    return int(value)


KGSU_FORMS = {'очная форма обучения': 'full-time',
              'очно-заочная форма обучения': 'part-time',
              'заочная форма обучения': 'extramural'}


def _kgsu_target(cell):
    text = clean(cell.get_text(' ', strip=True))
    if not text or text in ('-', '–', '—'):
        return 0
    mentions = re.findall(r'(\d{1,4})\s*мест[ао]?\b', text)
    with_dash = re.findall(r'[-–—]\s*(\d{1,4})\s*мест[ао]?\b', text)
    if not mentions or len(mentions) != len(with_dash):
        raise ValueError('catalog_source_structure_changed')
    return sum(int(value) for value in with_dash)


def _kgsu_rows(table, full_time):
    rows = []
    code = None
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        if len(cells) == 3:
            continue
        if full_time:
            if len(cells) == 12:
                value = clean(cells[0].get_text(' ', strip=True))
                if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value):
                    if code is None:
                        continue
                    raise ValueError('catalog_source_structure_changed')
                code = value
                fields = cells[1:]
            elif len(cells) == 11 and code:
                fields = cells
            else:
                continue
        else:
            if len(cells) == 7:
                value = clean(cells[0].get_text(' ', strip=True))
                if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value):
                    if code is None:
                        continue
                    raise ValueError('catalog_source_structure_changed')
                code = value
                fields = cells[1:]
            elif len(cells) == 6 and code:
                fields = cells
            else:
                continue
        title = clean(fields[0].get_text(' ', strip=True))
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        if full_time:
            special = _places(fields[1])
            separate = _places(fields[2])
            target = _kgsu_target(fields[3])
            general = _places(fields[4])
            paid = _places(fields[5])
        else:
            special = separate = target = general = 0
            paid = _places(fields[1])
        rows.append((code, title, special, separate, target, general, paid))
    return rows


def kgsu_plan_2026(doc, review):
    """Kurgan State University's official 2026 admission plan by study form.

    The full-time tables publish four budget columns (special, separate, target
    and general competition) plus paid places. The target-quota cell lists the
    customer places; their sum is the target quota. Part-time and extramural
    tables publish paid places only. A merged code cell repeats the direction
    for the next profile, so rows without a code inherit the previous one. The
    separate additional-admission plan is a later wave and is not merged here.
    """
    if review['university_id'] != 'miccedu-112' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    title = clean(doc.title.get_text(' ', strip=True)) if doc.title else ''
    forms = [form for label, form in KGSU_FORMS.items()
             if f'План приема {review["year"]} ({label})' in title]
    if len(forms) != 1:
        raise ValueError('catalog_campaign_mismatch')
    form = forms[0]
    if review.get('study_form') != form:
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    for table in doc.find_all('table'):
        for code, title_text, special, separate, target, general, paid in _kgsu_rows(
                table, form == 'full-time'):
            if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
                continue
            budget = special + separate + target + general
            key = f'{code}:{title_text}:{form}'
            if len(key) > 300 or any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=budget, paid_total=paid,
                          special_quota=special, separate_quota=separate,
                          target_quota=target)
            record = _record(key, title_text, code, form, totals)
            if budget > 0:
                record['funding'], record['seats'] = 'budget', budget
            elif paid > 0:
                record['funding'], record['seats'] = 'paid', paid
            else:
                continue
            _attach_place_groups(record, review, code, form, title_text,
                                 general=general, special=special, separate=separate,
                                 target=target, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['kgsu-plan-2026-v1'] = kgsu_plan_2026


IVGU_FORMS = {'full-time': 'Очная', 'part-time': 'Очно-заочная'}
IVGU_TOTALS = {'full-time': 349, 'part-time': 5}


IVGU_COLUMNS = ((0, 170), (170, 300), (300, 440), (440, 10 ** 6))


def _ivgu_lines(page):
    fragments = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            fragments.append((tm[5], tm[4], text))

    page.extract_text(visitor_text=visit)
    if not fragments:
        raise ValueError('catalog_source_structure_changed')
    fragments.sort(key=lambda fragment: (-fragment[0], fragment[1]))
    rows = []
    for y, x, text in fragments:
        if rows and abs(rows[-1][0] - y) <= 1:
            rows[-1][1].append((x, text))
        else:
            rows.append((y, [(x, text)]))
    lines = []
    for y, chunks in rows:
        cells = [''] * len(IVGU_COLUMNS)
        for x, text in sorted(chunks):
            for index, (low, high) in enumerate(IVGU_COLUMNS):
                if low <= x < high:
                    if index != 3:
                        cells[index] += text
                    break
            else:
                raise ValueError('catalog_source_structure_changed')
        seats = [(x, text) for x, text in chunks if x >= IVGU_COLUMNS[3][0]]
        cells[3] = clean(''.join(text for x, text in sorted(seats) if x < 490)
                         + ' '
                         + ''.join(text for x, text in sorted(seats) if x >= 490))
        lines.append((y, [clean(cell) for cell in cells]))
    return lines


def _ivgu_page_rows(page):
    lines = _ivgu_lines(page)
    body_top = next((y for y, cells in lines if cells[2] == 'Всего'), None)
    body = [(y, cells) for y, cells in lines if body_top is None or y < body_top]
    anchors = [y for y, cells in body
               if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[0])]
    if not anchors:
        raise ValueError('catalog_source_structure_changed')
    groups = {y: {'direction': [], 'programme': [], 'seats': []} for y in anchors}
    for y, cells in body:
        distances = sorted((abs(y - anchor), anchor) for anchor in anchors)
        if len(distances) > 1 and distances[0][0] == distances[1][0]:
            raise ValueError('catalog_source_structure_changed')
        group = groups[distances[0][1]]
        for name, value in (('direction', cells[1]), ('programme', cells[2]),
                            ('seats', cells[3])):
            if value:
                group[name].append((y, value))
    rows = []
    for y in sorted(anchors, reverse=True):
        group = groups[y]
        direction = clean(' '.join(text for _, text in sorted(
            group['direction'], key=lambda item: -item[0])))
        programme = clean(' '.join(text for _, text in sorted(
            group['programme'], key=lambda item: -item[0])))
        if not direction or not programme or len(group['seats']) != 1:
            raise ValueError('catalog_source_structure_changed')
        match = re.fullmatch(r'(\d{1,4})\s+(\d{1,4})', group['seats'][0][1])
        if match is None:
            raise ValueError('catalog_source_structure_changed')
        title = clean(f'{direction}: {programme}')
        rows.append((clean(next(cells[0] for line_y, cells in body if line_y == y)),
                     title, int(match.group(1)), int(match.group(2))))
    return rows


def _ivgu_rows(pdf):
    rows = []
    for page in pdf.pages:
        rows.extend(_ivgu_page_rows(page))
    return rows


def ivgu_kcp_2026(body, review):
    """Ivanovo State University's official 2026/2027 budget place plan.

    The PDF publishes one row per bachelor/specialist programme with full-time
    and part-time (очно-заочная) totals. It does not split quotas, so only the
    budget total becomes a programme and no competition group is invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-76' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in IVGU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 2:
        raise ValueError('catalog_source_structure_changed')
    heading = ' '.join((page.extract_text() or '') for page in pdf.pages)
    if '2026/2027' not in heading or 'контрольных цифр (бюджет)' not in heading:
        raise ValueError('catalog_campaign_mismatch')
    rows = _ivgu_rows(pdf)
    if sum(row[2] for row in rows) != IVGU_TOTALS['full-time']:
        raise ValueError('catalog_source_structure_changed')
    if sum(row[3] for row in rows) != IVGU_TOTALS['part-time']:
        raise ValueError('catalog_source_structure_changed')
    index = 2 if form == 'full-time' else 3
    records = []
    for code, title, full, part in rows:
        if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        seats = (full, part)[index - 2]
        if not seats:
            continue
        key = f'{code}:{title}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, code, form, dict(budget_total=seats))
        record['funding'], record['seats'] = 'budget', seats
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['ivgu-kcp-2026-v1'] = ivgu_kcp_2026


ISPU_LEVELS = {'bachelor': '03', 'specialist': '05'}


def _ispu_direction(cell):
    text = clean(cell.get_text(' ', strip=True))
    match = re.match(r'^(?:Направление|Специальность)\s+(\d{2}\.\d{2}\.\d{2})\s*[–-]?\s*(.+)$',
                     text)
    if match is None:
        raise ValueError('catalog_source_structure_changed')
    return match.group(1), match.group(2)


def _ispu_is_direction(cell):
    return re.match(r'^(?:Направление|Специальность)\s+\d{2}\.\d{2}\.\d{2}\b',
                    clean(cell.get_text(' ', strip=True))) is not None


def _ispu_profile(cell):
    text = clean(cell.get_text(' ', strip=True))
    for prefix in ('Профиль ', 'Специализация '):
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


def _ispu_full_rows(table):
    rows = []
    current = None
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        if len(cells) == 1 and _ispu_is_direction(cells[0]):
            current = _ispu_direction(cells[0])
        elif len(cells) == 11 and current:
            profile = _ispu_profile(cells[1])
            numbers = [_places(cell) for cell in cells[2:8]]
            total, general, special, separate, target, paid = numbers
            if total and total != general + special + separate + target:
                raise ValueError('catalog_source_structure_changed')
            if not total and not paid:
                raise ValueError('catalog_source_structure_changed')
            rows.append((current[0], current[1], profile, total, general,
                         special, separate, target, paid))
    return rows


def _ispu_extramural_rows(budget_table, paid_table):
    rows = {}
    current = None
    for tr in budget_table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        if len(cells) in (1, 4) and _ispu_is_direction(cells[0]):
            current = _ispu_direction(cells[0])
        elif len(cells) == 8 and current:
            profile = _ispu_profile(cells[1])
            total, general, special, separate, target = [_places(cell) for cell in cells[2:7]]
            if total and total != general + special + separate + target:
                raise ValueError('catalog_source_structure_changed')
            key = (current[0], profile)
            if key in rows:
                raise ValueError('catalog_program_identity_ambiguous')
            rows[key] = [current[1], total, general, special, separate, target, 0]
    current = None
    for tr in paid_table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        if len(cells) in (1, 4) and _ispu_is_direction(cells[0]):
            current = _ispu_direction(cells[0])
        elif len(cells) == 5 and current:
            profile = _ispu_profile(cells[1])
            paid = _places(cells[2])
            key = (current[0], profile)
            if key in rows:
                if rows[key][6]:
                    raise ValueError('catalog_program_identity_ambiguous')
                rows[key][6] = paid
            else:
                rows[key] = [current[1], 0, 0, 0, 0, 0, paid]
    return [(code, values[0], profile, values[1], values[2], values[3],
             values[4], values[5], values[6])
            for (code, profile), values in rows.items()]


def ispu_places_2026(doc, review):
    """Ivanovo State Power University's official 2026 place and score tables.

    The full-time table publishes total, main, special, separate, target and
    paid places for every profile. The extramural page separates budget and
    paid tables; they are joined by direction and profile. Every row closes to
    its published total and becomes one programme with competition groups.
    """
    if review['university_id'] != 'miccedu-78' or review['level'] not in ISPU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if f'Число мест для приёма в {review["year"]} году' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if form == 'full-time':
        if len(tables) != 1:
            raise ValueError('catalog_source_structure_changed')
        rows = _ispu_full_rows(tables[0])
    else:
        if len(tables) != 2:
            raise ValueError('catalog_source_structure_changed')
        rows = _ispu_extramural_rows(tables[0], tables[1])
    records = []
    for code, direction, profile, total, general, special, separate, target, paid in rows:
        if code.split('.')[1] != ISPU_LEVELS[review['level']]:
            continue
        title = clean(f'{direction}: {profile}')
        key = f'{code}:{profile}:{form}'
        if len(key) > 300 or any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=total, paid_total=paid,
                      special_quota=special, separate_quota=separate,
                      target_quota=target)
        record = _record(key, title, code, form, totals)
        if total > 0:
            record['funding'], record['seats'] = 'budget', total
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, code, form, title,
                             general=general, special=special, separate=separate,
                             target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['ispu-places-2026-v1'] = ispu_places_2026


KGASU_SECTIONS = {
    'Бакалавриат (Очная форма обучения)': ('bachelor', 'full-time'),
    'Специалитет (Очная форма обучения)': ('specialist', 'full-time'),
    'Бакалавриат (Заочная форма обучения)': ('bachelor', 'extramural'),
    'Бакалавриат (Очно-заочная форма обучения)': ('bachelor', 'part-time'),
}


def _kgasu_section(cells):
    if len(cells) != 1:
        return None
    return KGASU_SECTIONS.get(clean(cells[0].get_text(' ', strip=True)))


def _kgasu_budget(table):
    rows = {}
    section = None
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        found = _kgasu_section(cells)
        if found:
            section = found
            continue
        if not section or len(cells) != 7:
            continue
        code = clean(cells[0].get_text(' ', strip=True))
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            continue
        title = clean(cells[1].get_text(' ', strip=True))
        special = _places(cells[2])
        target_match = re.match(r'\s*(\d+)', clean(cells[3].get_text(' ', strip=True)))
        target = int(target_match.group(1)) if target_match else 0
        separate = _places(cells[4])
        general = _places(cells[5])
        total = _places(cells[6])
        if total != special + target + separate + general:
            raise ValueError('catalog_source_structure_changed')
        key = (section, code)
        if key in rows:
            raise ValueError('catalog_program_identity_ambiguous')
        rows[key] = dict(title=title, total=total, general=general, special=special,
                         separate=separate, target=target, paid=0)
    return rows


def _kgasu_paid(table):
    rows = {}
    section = None
    for tr in table.find_all('tr'):
        cells = tr.find_all(['th', 'td'], recursive=False)
        found = _kgasu_section(cells)
        if found:
            section = found
            continue
        if not section or len(cells) != 3:
            continue
        code = clean(cells[0].get_text(' ', strip=True))
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            continue
        title = clean(cells[1].get_text(' ', strip=True))
        match = re.match(r'\s*(\d+)', clean(cells[2].get_text(' ', strip=True)))
        if match is None:
            raise ValueError('catalog_invalid_places')
        key = (section, code)
        if key in rows:
            raise ValueError('catalog_program_identity_ambiguous')
        rows[key] = dict(title=title, paid=int(match.group(1)))
    return rows


def kgasu_kcp_2026(doc, review):
    """Kazan State University of Architecture and Civil Engineering 2026 plan.

    The page publishes a budget table with special, target, separate and
    general places, and a paid table. Programme-level rows close to their
    published totals; profile rows are subtotals of the same programme and are
    not published separately. Sections delimit level and study form.
    """
    if review['university_id'] != 'miccedu-86' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'extramural', 'part-time'):
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Количество мест' not in text or str(review['year']) not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 3:
        raise ValueError('catalog_source_structure_changed')
    budget = _kgasu_budget(tables[1])
    paid = _kgasu_paid(tables[2])
    scope = (review['level'], form)
    records = []
    for key in sorted(set(budget) | set(paid)):
        if key[0] != scope:
            continue
        code = key[1]
        source = budget.get(key) or paid[key]
        title = source['title']
        values = budget.get(key, dict(total=0, general=0, special=0,
                                      separate=0, target=0, paid=0))
        paid_total = paid.get(key, {}).get('paid', 0)
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f'{code}:{title}:{form}'
        if len(source_key) > 300 or any(record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=values['total'], paid_total=paid_total,
                      special_quota=values['special'], separate_quota=values['separate'],
                      target_quota=values['target'])
        record = _record(source_key, title, code, form, totals)
        if values['total'] > 0:
            record['funding'], record['seats'] = 'budget', values['total']
        elif paid_total > 0:
            record['funding'], record['seats'] = 'paid', paid_total
        else:
            continue
        _attach_place_groups(record, review, code, form, title,
                             general=values['general'], special=values['special'],
                             separate=values['separate'], target=values['target'],
                             paid=paid_total)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['kgasu-kcp-2026-v1'] = kgasu_kcp_2026


def isuct_plan_2026(doc, review):
    """IGCTU's official 2026 full-time bachelor place plan.

    Every row publishes the budget total, special, separate and target places
    plus paid places. General competition seats are the budget total minus the
    three quotas. The page's second block mixes part-time and extramural paid
    places without separating the forms and is out of this review's scope.
    """
    if review['university_id'] != 'miccedu-77' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Приемная кампания 2026' not in text:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    header = clean(tables[0].find('tr').get_text(' ', strip=True))
    if 'Количество бюджетных мест' not in header or 'Количество платных мест' not in header:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for tr in tables[0].find_all('tr')[1:]:
        cells = tr.find_all(['th', 'td'], recursive=False)
        if len(cells) != 6:
            raise ValueError('catalog_source_structure_changed')
        paragraphs = [clean(p.get_text(' ', strip=True)) for p in cells[0].find_all('p')]
        paragraphs = [p for p in paragraphs if p]
        match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$', paragraphs[0])
        if match is None:
            raise ValueError('catalog_source_structure_changed')
        code, direction = match.groups()
        programmes = [p for p in paragraphs[1:] if p.lower() != 'бакалавр']
        if not programmes:
            raise ValueError('catalog_source_structure_changed')
        title = clean(f'{direction} — {"; ".join(programmes)}')
        if len(title) > 280:
            title = title[:277].rsplit(' ', 1)[0] + '…'
        source_key = f'{code}:{direction}:{programmes[0]}:full-time'
        if len(source_key) > 300 or any(record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        budget, special, separate, target, paid = [_places(cell) for cell in cells[1:6]]
        if budget < special + separate + target:
            raise ValueError('catalog_source_structure_changed')
        general = budget - special - separate - target
        totals = dict(budget_total=budget, paid_total=paid,
                      special_quota=special, separate_quota=separate,
                      target_quota=target)
        record = _record(source_key, title, code, 'full-time', totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, code, 'full-time', title,
                             general=general, special=special, separate=separate,
                             target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['isuct-plan-2026-v1'] = isuct_plan_2026


CSU_LEVELS = {'bachelor': '03', 'specialist': '05'}
CSU_FORMS = ('full-time', 'part-time', 'extramural')
CSU_EXPECTED = {
    ('bachelor', 'full-time'): (53, 798, 1122),
    ('bachelor', 'part-time'): (17, 7, 711),
    ('bachelor', 'extramural'): (19, 169, 706),
    ('specialist', 'full-time'): (19, 131, 467),
    ('specialist', 'part-time'): (0, 0, 0),
    ('specialist', 'extramural'): (7, 0, 255),
}


def _csu_text(value):
    value = re.sub(r'(?<=[А-Яа-яA-Za-z])\s*-\s*(?=[А-Яа-яA-Za-z])', '-', value)
    return clean(value)


def _csu_title(value):
    value = _csu_text(value)
    half = len(value) // 2
    if len(value) % 2 == 1 and value[half] == ' ' and value[:half] == value[half + 1:]:
        value = value[:half]
    return value


def _csu_numbers(value):
    tokens = value.split()
    if (len(tokens) >= 6
            and all(re.fullmatch(r'\d{1,4}', token) for token in tokens[-6:])):
        return ' '.join(tokens[:-6]).strip(), [int(token) for token in tokens[-6:]]
    return value.strip(), None


def _csu_rows(pdf):
    rows = []
    for page in pdf.pages:
        text = page.extract_text() or ''
        if 'филиал' in text.casefold():
            continue
        current = None
        for line in text.splitlines():
            value = clean(line)
            if not value:
                continue
            matches = list(re.finditer(r'(?<!\d)(\d{2}\.\d{2}\.\d{2})(?!\d)', value))
            if matches:
                if current:
                    rows.append(current)
                    current = None
                for index, match in enumerate(matches):
                    end = matches[index + 1].start() if index + 1 < len(matches) else len(value)
                    body, numbers = _csu_numbers(value[match.end():end].strip())
                    current = {'code': match.group(1),
                               'parts': [body] if body else [],
                               'numbers': numbers}
                    if numbers is not None:
                        rows.append(current)
                        current = None
                continue
            if current:
                body, numbers = _csu_numbers(value)
                if body:
                    current['parts'].append(body)
                if numbers is not None:
                    current['numbers'] = numbers
                    rows.append(current)
                    current = None
    if current:
        rows.append(current)
    return rows


def csu_kcp_2026(body, review):
    """Chelyabinsk State University's official 2026/2027 KCP and paid plan.

    The PDF publishes one row per programme with budget and paid places for the
    full-time, part-time and extramural forms. Branch departments are excluded;
    only the head university is in scope. The document does not split quotas, so
    no competition groups are invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-324' or review['level'] not in CSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in CSU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 12:
        raise ValueError('catalog_source_structure_changed')
    rows = _csu_rows(pdf)
    if any(row['numbers'] is None for row in rows):
        raise ValueError('catalog_source_structure_changed')
    totals = {}
    for level, suffix in CSU_LEVELS.items():
        for index, _form in enumerate(CSU_FORMS):
            selected = [row for row in rows
                        if row['code'].split('.')[1] == suffix
                        and (row['numbers'][index] or row['numbers'][index + 3])]
            totals[(level, _form)] = (
                len(selected),
                sum(row['numbers'][index] for row in selected),
                sum(row['numbers'][index + 3] for row in selected))
    if totals != CSU_EXPECTED:
        raise ValueError('catalog_source_structure_changed')
    index = CSU_FORMS.index(form)
    records = []
    for row in rows:
        code = row['code']
        numbers = row['numbers']
        if code.split('.')[1] != CSU_LEVELS[review['level']]:
            continue
        budget = numbers[index]
        paid = numbers[index + 3]
        if not budget and not paid:
            continue
        title = _csu_title(clean(' '.join(row['parts'])))
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f'{code}:{title}:{form}'
        if len(source_key) > 300 or any(
                record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(source_key, title, code, form,
                         dict(budget_total=budget, paid_total=paid))
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['csu-kcp-2026-v1'] = csu_kcp_2026


VLSU_SECTIONS = {
    'Бакалавриат': 'bachelor',
    'Специалитет': 'specialist',
    'Магистратура': 'master',
    'Бакалавриат МИВлГУ': 'branch',
    'Специалитет МИВлГУ': 'branch',
    'Магистратура МИВлГУ': 'branch',
}
VLSU_FORMS = ('full-time', 'part-time', 'extramural')
VLSU_EXPECTED = {
    'bachelor': (1205, 906, 561, 1381),
    'specialist': (41, 97, 58, 63),
    'master': (321, 480, 165, 635),
}
VLSU_SUBSET = {
    ('bachelor', 'full-time'): (42, 795, 635),
    ('bachelor', 'part-time'): (3, 0, 536),
    ('bachelor', 'extramural'): (22, 0, 1026),
    ('specialist', 'full-time'): (4, 41, 85),
    ('specialist', 'part-time'): (2, 0, 58),
    ('specialist', 'extramural'): (1, 0, 16),
}
VLSU_NUMBER = re.compile(r'((?:\d{1,4}|-)(?:\s+(?:\d{1,4}|-)){3})(?:\s+ДТ)?\s*$')
VLSU_CODE = re.compile(r'(\d{2}\.\d{2}\.\d{2})')
VLSU_DIRECTION_END = 30


def _vlsu_text(value):
    value = re.sub(r'(?<=[А-Яа-яA-Za-z])\s*-\s*(?=[А-Яа-яA-Za-z])', '-', value)
    return clean(value)


def _vlsu_direction(line):
    value = line[:VLSU_DIRECTION_END]
    if len(line) > VLSU_DIRECTION_END and line[VLSU_DIRECTION_END] not in (' ', ''):
        value = value.rsplit(' ', 1)[0]
    return clean(value)


def _vlsu_entries(pdf):
    entries = []
    section = None
    for page in pdf.pages:
        lines = (page.extract_text(extraction_mode='layout') or '').splitlines()
        anchors = []
        for index, line in enumerate(lines):
            marker = line.strip()
            if marker in VLSU_SECTIONS:
                section = VLSU_SECTIONS[marker]
            found = VLSU_NUMBER.search(line)
            if not found:
                continue
            direction = _vlsu_direction(line)
            profile = clean(VLSU_CODE.sub(' ', line[VLSU_DIRECTION_END:70]))
            if not direction and not profile:
                continue
            numbers = [None if token == '-' else int(token)
                       for token in found.group(1).split()]
            codes = VLSU_CODE.findall(line)
            anchors.append({'line': index, 'numbers': numbers, 'section': section,
                            'code': codes[0] if codes else None})
        if not anchors:
            continue
        page_entries = []
        current = None
        for index, line in enumerate(lines):
            text = _vlsu_direction(line)
            if not text:
                continue
            if text[0].isupper():
                if current:
                    page_entries.append(current)
                current = {'start': index, 'end': index, 'parts': [text]}
            elif current:
                current['end'] = index
                current['parts'].append(text)
        if current:
            page_entries.append(current)
        for anchor in anchors:
            nearest = min(
                page_entries,
                key=lambda entry: 0 if entry['start'] <= anchor['line'] <= entry['end']
                else min(abs(anchor['line'] - entry['start']),
                         abs(anchor['line'] - entry['end'])))
            nearest.setdefault('anchors', []).append(anchor)
        for entry in page_entries:
            if not entry.get('anchors'):
                continue
            codes = [anchor['code'] for anchor in entry['anchors'] if anchor['code']]
            if not codes:
                for index in range(max(0, entry['start'] - 1),
                                   min(len(lines), entry['end'] + 2)):
                    codes += VLSU_CODE.findall(lines[index])
            if not codes:
                for distance in range(1, 6):
                    for index in (entry['start'] - distance, entry['end'] + distance):
                        if 0 <= index < len(lines):
                            codes += VLSU_CODE.findall(lines[index])
                    if codes:
                        break
            if not codes:
                continue
            entries.append({'code': codes[0],
                            'title': _vlsu_text(clean(' '.join(entry['parts']))),
                            'section': entry['anchors'][0]['section'],
                            'anchors': entry['anchors']})
    return entries


def vlsu_kcp_2026(body, review):
    """Vladimir State University's official 2026/2027 place plan.

    The appendix publishes full-time budget and contract places and part-time
    and extramural contract places. Only directions with a single published
    place row are included; directions split into several profile rows and the
    Murom branch remain unconfirmed. Quotas are not split in this document, so
    no competition groups are invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-30' or review['level'] not in (
            'bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in VLSU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 9:
        raise ValueError('catalog_source_structure_changed')
    entries = _vlsu_entries(pdf)
    totals = {}
    for level in VLSU_EXPECTED:
        counts = [0, 0, 0, 0]
        for entry in entries:
            if entry['section'] != level:
                continue
            for anchor in entry['anchors']:
                for index, value in enumerate(anchor['numbers']):
                    counts[index] += value or 0
        totals[level] = tuple(counts)
    if totals != VLSU_EXPECTED:
        raise ValueError('catalog_source_structure_changed')
    index = VLSU_FORMS.index(form)
    records = []
    for entry in entries:
        if entry['section'] != review['level'] or len(entry['anchors']) != 1:
            continue
        numbers = entry['anchors'][0]['numbers']
        if len(numbers) != 4:
            raise ValueError('catalog_source_structure_changed')
        if form == 'full-time':
            budget, paid = numbers[0], numbers[1]
            admission_totals = dict(budget_total=budget, paid_total=paid)
        else:
            budget, paid = 0, numbers[index + 1]
            admission_totals = dict(paid_total=paid)
        if not budget and not paid:
            continue
        title = entry['title']
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f"{entry['code']}:{title}:{form}"
        if len(source_key) > 300 or any(
                record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(source_key, title, entry['code'], form, admission_totals)
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        records.append(record)
    expected = VLSU_SUBSET.get((review['level'], form))
    actual = (len(records),
              sum((record['admission_totals'] or {}).get('budget_total') or 0
                  for record in records),
              sum((record['admission_totals'] or {}).get('paid_total') or 0
                  for record in records))
    if expected != actual:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['vlsu-kcp-2026-v1'] = vlsu_kcp_2026


SYKTSU_BACHELOR_EXPECTED = {
    'full-time': (41, 736),
    'extramural': (9, 149),
}
SYKTSU_BACHELOR_COLUMNS = (
    ('total', 334), ('ft_kcp', 374), ('ft_separate', 417), ('ft_special', 461),
    ('ft_target', 507), ('ft_general', 553), ('ext_kcp', 594),
    ('ext_separate', 645), ('ext_special', 690), ('ext_target', 735),
    ('ext_general', 780),
)


def _syktsu_column(x):
    return min(SYKTSU_BACHELOR_COLUMNS, key=lambda column: abs(column[1] - x))[0]


def _syktsu_merge(items):
    lines = []
    for y, x, text in sorted(items, key=lambda item: (-item[0], item[1])):
        if lines and abs(lines[-1][0] - y) <= 1.5:
            lines[-1][1].append((x, text))
        else:
            lines.append([y, [(x, text)]])
    output = []
    for _y, chunks in lines:
        chunks.sort()
        text = ''
        last_x = 0
        last_chunk = ''
        for x, chunk in chunks:
            if not text:
                text = chunk
            elif text.endswith(' ') or chunk.startswith(' '):
                text = text.rstrip() + ' ' + chunk.lstrip()
            elif x - (last_x + len(last_chunk) * 5.5) > 2:
                text += ' ' + chunk
            else:
                text += chunk
            last_x, last_chunk = x, chunk
        output.append(clean(text))
    merged = []
    for line in output:
        if (merged and re.fullmatch(r'[а-яё]{1,3}[).,;]?', line)
                and merged[-1][-1:].islower()):
            merged[-1] += line
        else:
            merged.append(line)
    return clean(' '.join(merged))


def _syktsu_overlap(first, second):
    if not first:
        return second
    if not second:
        return first
    first, second = clean(first), clean(second)
    for length in range(min(len(first), len(second)), 0, -1):
        if first[-length:].casefold() == second[:length].casefold():
            return first + second[length:]
    return first + ' ' + second


def _syktsu_fix(value):
    value = re.sub(r'(?<=[А-Яа-яA-Za-z])\s*-\s*(?=[А-Яа-яA-Za-z])', '-', value)
    return clean(value)


def _syktsu_bachelor_rows(pdf):
    rows = []
    code = None
    for page in pdf.pages:
        fragments = []

        def visit(text, cm, tm, font_dict, font_size):
            if text.strip():
                fragments.append((round(tm[5], 1), round(tm[4], 1), text))

        page.extract_text(visitor_text=visit)
        indices = [(y, int(text.strip())) for y, x, text in fragments
                   if x < 60 and re.fullmatch(r'\d{1,3}', text.strip())]
        indices.sort(key=lambda item: -item[0])
        for position, (line_y, position_number) in enumerate(indices):
            next_y = indices[position + 1][0] if position + 1 < len(indices) else -1e9
            block = [item for item in fragments
                     if next_y < item[0] <= line_y + 1.5]
            row_code = None
            direction = []
            profile = []
            numeric = {}
            for y, x, text in block:
                value = text.strip()
                if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value) and 60 <= x < 110:
                    row_code = value
                elif 110 <= x < 205:
                    direction.append((y, x, text))
                elif 205 <= x < 320:
                    profile.append((y, x, text))
                elif x >= 320 and re.fullmatch(r'\d{1,4}', value):
                    column = _syktsu_column(x)
                    numeric.setdefault((column, y), []).append((x, value))
            numbers = {}
            for (column, _y), values in numeric.items():
                values.sort()
                numbers[column] = int(''.join(value for _x, value in values))
            if row_code:
                code = row_code
            rows.append({'page': page, 'position': position_number, 'code': code,
                         'direction': _syktsu_merge(direction),
                         'profile': _syktsu_merge(profile), 'numbers': numbers})
    grouped = {}
    for row in rows:
        grouped.setdefault(row['code'], []).append(row)
    for group in grouped.values():
        merged = ''
        for row in group:
            merged = _syktsu_overlap(merged, row['direction'])
        for row in group:
            title = _syktsu_fix(merged)
            profile = _syktsu_fix(row['profile'])
            if (profile and profile.casefold() != merged.casefold()
                    and profile.casefold() not in merged.casefold()):
                title = clean(f'{merged} — {profile}')
            row['title'] = title
    return rows


def syktsu_bachelor_kcp_2026(body, review):
    """Syktyvkar State University's official 2026/2027 bachelor KCP plan.

    The PDF publishes full-time and extramural budget places with separate,
    special and target quotas. Paid places are published in a separate contract
    document and are not merged here. Every published row closes to its quota
    sum and becomes one programme with competition groups.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-281' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 3:
        raise ValueError('catalog_source_structure_changed')
    rows = _syktsu_bachelor_rows(pdf)
    prefix = 'ft' if form == 'full-time' else 'ext'
    selected = []
    for row in rows:
        numbers = row['numbers']
        total = numbers.get(f'{prefix}_kcp', 0)
        if not total:
            continue
        quotas = (numbers.get(f'{prefix}_separate', 0),
                  numbers.get(f'{prefix}_special', 0),
                  numbers.get(f'{prefix}_target', 0),
                  numbers.get(f'{prefix}_general', 0))
        if total != sum(quotas):
            raise ValueError('catalog_source_structure_changed')
        selected.append((row, total, quotas))
    actual = (len(selected), sum(total for _row, total, _quotas in selected))
    if actual != SYKTSU_BACHELOR_EXPECTED[form]:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row, total, (separate, special, target, general) in selected:
        title = row['title']
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f"{row['code']}:{title}:{form}"
        if len(source_key) > 300 or any(
                record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(source_key, title, row['code'], form,
                         dict(budget_total=total, separate_quota=separate,
                              special_quota=special, target_quota=target))
        record['funding'], record['seats'] = 'budget', total
        _attach_place_groups(record, review, row['code'], form, title,
                             general=general, special=special,
                             separate=separate, target=target)
        records.append(record)
    return records


PDF_EXTRACTORS['syktsu-bachelor-kcp-2026-v1'] = syktsu_bachelor_kcp_2026


SYKTSU_SPECIALIST_EXPECTED = (3, 102)


def _syktsu_specialist_rows(pdf):
    page = pdf.pages[0]
    fragments = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            fragments.append((round(tm[5], 1), round(tm[4], 1), text))

    page.extract_text(visitor_text=visit)
    indices = [(y, int(text.strip())) for y, x, text in fragments
               if x < 60 and re.fullmatch(r'\d{1,3}', text.strip())]
    indices.sort(key=lambda item: -item[0])
    rows = []
    for position, (line_y, _position_number) in enumerate(indices):
        next_y = indices[position + 1][0] if position + 1 < len(indices) else -1e9
        block = [item for item in fragments if next_y < item[0] <= line_y + 1.5]
        code = None
        name = []
        specialization = []
        numbers = {}
        for y, x, text in block:
            value = text.strip()
            if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value) and 60 <= x < 110:
                code = value
            elif 110 <= x < 250:
                name.append((y, x, text))
            elif 250 <= x < 380:
                specialization.append((y, x, text))
            elif x >= 380 and re.fullmatch(r'\d{1,4}', value):
                if x < 430:
                    numbers['total'] = int(value)
                elif x < 490:
                    numbers['budget'] = int(value)
                elif x < 560:
                    numbers['separate'] = int(value)
                elif x < 640:
                    numbers['special'] = int(value)
                elif x < 710:
                    numbers['target'] = int(value)
                else:
                    numbers['general'] = int(value)
        if code is None:
            raise ValueError('catalog_source_structure_changed')
        rows.append({'code': code, 'name': _syktsu_merge(name),
                     'specialization': _syktsu_merge(specialization),
                     'numbers': numbers})
    return rows


def syktsu_specialist_kcp_2026(body, review):
    """Syktyvkar State University's official 2026/2027 specialist KCP plan.

    The PDF publishes one full-time row per specialty with budget places and
    separate, special and target quotas. Paid places are published separately
    and are not merged. Every row closes to its quota sum and becomes one
    programme with competition groups.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-281' or review['level'] != 'specialist':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 1:
        raise ValueError('catalog_source_structure_changed')
    rows = _syktsu_specialist_rows(pdf)
    total = sum(row['numbers']['budget'] for row in rows)
    if (len(rows), total) != SYKTSU_SPECIALIST_EXPECTED:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows:
        numbers = row['numbers']
        if numbers['budget'] != (numbers.get('separate', 0)
                                 + numbers.get('special', 0)
                                 + numbers.get('target', 0)
                                 + numbers.get('general', 0)):
            raise ValueError('catalog_source_structure_changed')
        title = _syktsu_fix(row['name'])
        specialization = _syktsu_fix(row['specialization'])
        if specialization and specialization.casefold() not in title.casefold():
            title = clean(f'{title} — {specialization}')
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f"{row['code']}:{title}:full-time"
        if len(source_key) > 300 or any(
                record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(source_key, title, row['code'], 'full-time',
                         dict(budget_total=numbers['budget'],
                              separate_quota=numbers.get('separate', 0),
                              special_quota=numbers.get('special', 0),
                              target_quota=numbers.get('target', 0)))
        record['funding'], record['seats'] = 'budget', numbers['budget']
        _attach_place_groups(record, review, row['code'], 'full-time', title,
                             general=numbers.get('general', 0),
                             special=numbers.get('special', 0),
                             separate=numbers.get('separate', 0),
                             target=numbers.get('target', 0))
        records.append(record)
    return records


PDF_EXTRACTORS['syktsu-specialist-kcp-2026-v1'] = syktsu_specialist_kcp_2026


SAMGTU_COLUMNS = {
    'budget': (270, 330),
    'separate': (340, 405),
    'special': (408, 465),
    'target': (468, 530),
    'paid_full': (535, 625),
    'paid_part': (628, 712),
    'paid_extramural': (715, 810),
}
SAMGTU_LEVELS = {'bachelor': '03', 'specialist': '05'}
SAMGTU_FORMS = {'full-time': 'paid_full', 'part-time': 'paid_part',
                'extramural': 'paid_extramural'}
SAMGTU_TOTALS = {
    'bachelor': (47, 1760, 189, 189, 239, 1065, 863, 926),
    'specialist': (9, 200, 24, 24, 14, 225, 18, 430),
}
SAMGTU_BREAK = ('ИТОГО',)
SAMGTU_SKIP = ('Приложение', 'Количество мест', 'в рамках', 'контрольных',
               'учебный год', 'в ФГБОУ', 'Бакалавриат', 'СПЕЦИАЛИТЕТ',
               'МАГИСТРАТУРА', 'Код', 'Наименование', 'Из них',
               'По договорам', 'мест', 'бюджетных', 'квоты', 'платных',
               'образовательных', 'услуг', 'Очная', 'Очно', 'заочная', 'Заочная')


def _samgtu_places(value):
    if not value:
        return 0
    if not re.fullmatch(r'\d{1,6}', value):
        raise ValueError('catalog_invalid_places')
    return int(value)


def _samgtu_rows(pdf):
    """Recover the rotated-cell table from the official plan page fragments."""
    items = []
    for page_index in range(1, 6):
        fragments = []

        def visit(text, cm, tm, font_dict, font_size):
            if text.strip():
                fragments.append((round(tm[5], 1), round(tm[4], 1), text))

        pdf.pages[page_index].extract_text(visitor_text=visit)
        fragments.sort(key=lambda fragment: (-fragment[0], fragment[1]))
        items.extend((page_index, y, x, text) for y, x, text in fragments)
    anchors = [index for index, (page, y, x, text) in enumerate(items)
               if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}\.?', text.strip())]
    rows = []
    for position, anchor_index in enumerate(anchors):
        page, y, x, text = items[anchor_index]
        code = text.strip().rstrip('.')
        end = anchors[position + 1] if position + 1 < len(anchors) else len(items)
        title_parts = []
        for ipage, iy, ix, itext in items[anchor_index + 1:end]:
            if not 100 <= ix < 270:
                continue
            value = itext.strip()
            if value.startswith(SAMGTU_BREAK):
                break
            if value.startswith(SAMGTU_SKIP):
                continue
            title_parts.append(itext)
        title = clean(' '.join(title_parts))
        numbers = {}
        for key, (left, right) in SAMGTU_COLUMNS.items():
            value = ''.join(part for ipage, iy, ix, part in items[anchor_index:end]
                            if ipage == page and abs(iy - y) <= 0.6 and left <= ix < right)
            numbers[key] = _samgtu_places(value.strip())
        rows.append(dict(code=code, title=title, **numbers))
    return rows


def samgtu_kcp_2026(body, review):
    """Samara State Technical University's official 2026 head-university plan.

    The rotated PDF publishes one row per direction with full-time budget,
    separate, special and target places plus paid places for each study form.
    The table itself does not split the budget columns by form; the same
    official plan's online catalogue shows no budget places in part-time or
    extramural forms, so those forms publish paid places only. Pages one, eight
    and nine have no text layer and are not used: page one is the cover and the
    later pages are branch appendices, which are outside this head-university
    review.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-252' or review['level'] not in SAMGTU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in SAMGTU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 9:
        raise ValueError('catalog_source_structure_changed')
    heading = ' '.join(page.extract_text() or '' for page in pdf.pages[1:6])
    if ('2026/27' not in heading
            or 'Самарский государственный технический университет' not in heading):
        raise ValueError('catalog_campaign_mismatch')
    rows = _samgtu_rows(pdf)
    suffix = SAMGTU_LEVELS[review['level']]
    scoped = [row for row in rows if row['code'].split('.')[1] == suffix]
    observed = (len(scoped), sum(row['budget'] for row in scoped),
                sum(row['separate'] for row in scoped),
                sum(row['special'] for row in scoped),
                sum(row['target'] for row in scoped),
                sum(row['paid_full'] for row in scoped),
                sum(row['paid_part'] for row in scoped),
                sum(row['paid_extramural'] for row in scoped))
    if observed != SAMGTU_TOTALS[review['level']]:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in scoped:
        if form == 'full-time':
            budget = row['budget']
            paid = row['paid_full']
            if not budget and not paid:
                continue
            general = budget - row['separate'] - row['special'] - row['target']
            if general < 0:
                raise ValueError('catalog_source_structure_changed')
            special, separate, target = row['special'], row['separate'], row['target']
            totals = dict(budget_total=budget, paid_total=paid,
                          special_quota=special, separate_quota=separate,
                          target_quota=target)
        else:
            budget = 0
            paid = row[SAMGTU_FORMS[form]]
            if not paid:
                continue
            general = special = separate = target = 0
            totals = dict(budget_total=0, paid_total=paid)
        key = f'{row["code"]}:{row["title"]}:{form}'
        if (not row['title'] or len(row['title']) > 300 or len(key) > 300
                or any(record['source_key'] == key for record in records)):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, row['title'], row['code'], form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, row['code'], form, row['title'],
                             general=general, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['samgtu-kcp-2026-v1'] = samgtu_kcp_2026


SSEU_FORMS = {'full-time': (0, 'очной форме обучения'),
              'extramural': (1, 'заочной форме обучения'),
              'part-time': (2, 'очно-заочной форме обучения')}
SSEU_TOTALS = {
    ('bachelor', 'full-time'): (11, 116, 822, 35),
    ('bachelor', 'extramural'): (1, 0, 101, 0),
    ('bachelor', 'part-time'): (9, 63, 559, 10),
    ('specialist', 'full-time'): (3, 3, 297, 0),
    ('specialist', 'part-time'): (2, 0, 177, 0),
}
SSEU_ROW = re.compile(r'^(.*?)\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$')


def _sseu_rows(page):
    rows = []
    buffer = []
    started = False
    for line in (clean(value) for value in (page.extract_text() or '').splitlines()):
        if line.startswith('Укрупненная группа'):
            started = True
            buffer = []
            continue
        if not started or not line:
            continue
        if line.startswith('"') or '", в т.ч.' in line:
            continue
        if line.startswith(('ПРИНЯТЫ', 'ПРИЛОЖЕНИЕ', 'Документ подписан',
                            'Информация о владельце', 'ФИО:', 'Должность:',
                            'Дата подписания:', 'Уникальный программный ключ:')):
            break
        match = SSEU_ROW.match(line)
        if match:
            prefix, *numbers = match.groups()
            title = clean(' '.join(buffer + ([prefix] if prefix else [])))
            rows.append((title, *map(int, numbers)))
            buffer = []
        else:
            buffer.append(line)
    return rows


def sseu_plan_2026(body, review):
    """Samara State Economic University's official 2026 head-university plan.

    The signed appendix publishes the head university's bachelor and specialist
    directions for each study form with a budget total, paid total and the
    foreign-citizen part of paid places. Quotas are explicitly not detailed, so
    no quota split or competition group is invented. Master's and branch pages
    are outside this review.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-254' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in SSEU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    index, marker = SSEU_FORMS[form]
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 7:
        raise ValueError('catalog_source_structure_changed')
    heading = pdf.pages[index].extract_text() or ''
    if ('2026-2027' not in heading or marker not in heading
            or 'ФГАОУ ВО «СГЭУ»' not in heading or 'Сызранском филиале' in heading):
        raise ValueError('catalog_campaign_mismatch')
    rows = _sseu_rows(pdf.pages[index])
    specialist = review['level'] == 'specialist'
    scoped = [row for row in rows if ('(специалитет)' in row[0]) == specialist]
    expected = SSEU_TOTALS.get((review['level'], form))
    if expected is None:
        raise ValueError('catalog_incomplete_document')
    observed = (len(scoped), sum(row[1] for row in scoped),
                sum(row[2] for row in scoped), sum(row[4] for row in scoped))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for title, budget, paid, _paid_prof, foreign in scoped:
        if not budget and not paid:
            continue
        key = f'{title}:{form}'
        if (not title or len(title) > 300 or len(key) > 300
                or any(record['source_key'] == key for record in records)):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid)
        if foreign:
            totals['paid_foreign'] = foreign
        record = _record(key, title, None, form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['sseu-plan-2026-v1'] = sseu_plan_2026


PENZGTU_LEVELS = {'bachelor': '03', 'specialist': '05'}
PENZGTU_FORMS = {'full-time': 'Очная', 'part-time': 'Очно-заоч.',
                 'extramural': 'Заочная'}
PENZGTU_TOTALS = {
    ('bachelor', 'full-time'): (12, 359),
    ('specialist', 'full-time'): (1, 25),
    ('bachelor', 'part-time'): (1, 20),
    ('bachelor', 'extramural'): (9, 126),
}


def _penzgtu_table(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get('blocks'), list):
        raise ValueError('catalog_source_structure_changed')
    html = None
    for block in payload['blocks']:
        if not isinstance(block, dict) or block.get('block_type') != 'tabs_content':
            continue
        content = block.get('content')
        if not isinstance(content, dict) or not isinstance(content.get('tabs'), list):
            continue
        for tab in content['tabs']:
            if isinstance(tab, dict) and isinstance(tab.get('content'), str) \
                    and 'Количество бюджетных мест' in tab['content']:
                html = tab['content']
    if html is None or '2026/2027' not in html:
        raise ValueError('catalog_campaign_mismatch')
    table = BeautifulSoup(html, 'html.parser').find('table')
    if table is None:
        raise ValueError('catalog_source_structure_changed')
    rows = table.find_all('tr')
    header = [clean(cell.get_text(' ', strip=True))
              for cell in rows[0].find_all(['th', 'td'], recursive=False)]
    if header != ['Код', 'Направление', 'Очная', 'Очно-заоч.', 'Заочная']:
        raise ValueError('catalog_source_structure_changed')
    result = []
    for tr in rows[1:]:
        cells = [clean(cell.get_text(' ', strip=True))
                 for cell in tr.find_all(['th', 'td'], recursive=False)]
        if len(cells) != 5:
            raise ValueError('catalog_source_structure_changed')
        code, title, *values = cells
        if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            raise ValueError('catalog_program_identity_ambiguous')
        result.append((code, title, dict(zip(('Очная', 'Очно-заоч.', 'Заочная'), values))))
    return result


def penzgtu_kcp_2026(payload, review):
    """Penza State Technological University's official 2026 budget plan.

    The admission-rules page publishes a text table of budget places by
    direction and study form for 2026/2027. The page's paid-place appendix is a
    scan without a text layer, so paid totals are omitted rather than guessed;
    the same table does not publish quota details, so no competition group is
    invented.
    """
    if review['university_id'] != 'miccedu-192' or review['level'] not in PENZGTU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in PENZGTU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    suffix = PENZGTU_LEVELS[review['level']]
    column = PENZGTU_FORMS[form]
    records = []
    for code, title, values in _penzgtu_table(payload):
        if code.split('.')[1] != suffix:
            continue
        value = values[column]
        if value in ('—', '-', ''):
            continue
        if not re.fullmatch(r'\d{1,6}', value):
            raise ValueError('catalog_invalid_places')
        seats = int(value)
        if not seats:
            continue
        key = f'{code}:{title}:{form}'
        if (not title or len(title) > 300 or len(key) > 300
                or any(record['source_key'] == key for record in records)):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(key, title, code, form, dict(budget_total=seats))
        record['funding'], record['seats'] = 'budget', seats
        records.append(record)
    observed = (len(records), sum(record['admission_totals']['budget_total']
                                  for record in records))
    if observed != PENZGTU_TOTALS[(review['level'], form)]:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


JSON_EXTRACTORS['penzgtu-kcp-2026-v1'] = penzgtu_kcp_2026


PGUAS_LEVELS = {'bachelor': '03', 'specialist': '05'}
PGUAS_FORMS = {'Очная форма': 'full-time', 'Очно-заочная форма': 'part-time',
               'Заочная форма': 'extramural'}
PGUAS_TOTALS = {
    ('bachelor', 'full-time'): (15, 527, 443),
    ('specialist', 'full-time'): (2, 73, 60),
    ('bachelor', 'part-time'): (3, 4, 140),
    ('bachelor', 'extramural'): (4, 40, 200),
    ('specialist', 'extramural'): (1, 25, 50),
}


def pguas_enroll_2026(payload, review):
    """Penza State University of Architecture and Construction's 2026 plan.

    The official 2026 competition-list API publishes one row per head-university
    speciality and study form with general-competition, special, separate,
    target and paid places. The table is the live published plan and closes to
    its own totals; branch rows are absent from this endpoint.
    """
    if review['university_id'] != 'miccedu-195' or review['level'] not in PGUAS_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    reverse = {value: key for key, value in PGUAS_FORMS.items()}
    if form not in reverse:
        raise ValueError('catalog_university_scope_mismatch')
    if (not isinstance(payload, dict) or payload.get('state') != 1
            or not isinstance(payload.get('data'), list)):
        raise ValueError('catalog_source_structure_changed')
    suffix = PGUAS_LEVELS[review['level']]
    source_form = reverse[form]
    records = []
    for item in payload['data']:
        if (not isinstance(item, dict) or not isinstance(item.get('form'), dict)
                or item['form'].get('formName') != source_form):
            continue
        code = item.get('specialtyCode')
        title = clean(item.get('specialtyName') or '')
        if not isinstance(code, str) or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code):
            continue
        if code.split('.')[1] != suffix:
            continue
        numbers = {}
        for field in ('budgetNo', 'quotaNo', 'specQuotaNo', 'targetNo', 'paidNo'):
            value = item.get(field) or 0
            if type(value) is not int or value < 0:
                raise ValueError('catalog_source_structure_changed')
            numbers[field] = value
        general = numbers['budgetNo']
        special = numbers['quotaNo']
        separate = numbers['specQuotaNo']
        target = numbers['targetNo']
        paid = numbers['paidNo']
        budget = general + special + separate + target
        if not budget and not paid:
            continue
        key = f'{code}:{title}:{form}'
        if (not title or len(title) > 300 or len(key) > 300
                or any(record['source_key'] == key for record in records)):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid,
                      special_quota=special, separate_quota=separate,
                      target_quota=target)
        record = _record(key, title, code, form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, code, form, title,
                             general=general, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records))
    if observed != PGUAS_TOTALS[(review['level'], form)]:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


JSON_EXTRACTORS['pguas-enroll-2026-v1'] = pguas_enroll_2026


TSTU_FORMS = {'Очная': 'full-time', 'Очно-заочная': 'part-time',
              'Заочная': 'extramural'}


def tstu_plan_2026(doc, review):
    """Tver State Technical University's official 2026 admission plan.

    The bachelor/specialist page publishes one block per profile and study
    form with the budget total, target, special and separate quotas and paid
    places. Absent quota lines mean zero for that profile; the budget total
    must close to the published quotas and the general-competition remainder.
    Only profiles with a published budget or paid total are kept.
    """
    if review['university_id'] != 'miccedu-286' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'part-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    text = clean(doc.get_text(' ', strip=True))
    if 'Прием' not in text or '2026' not in text or 'Форма обучения' not in text:
        raise ValueError('catalog_campaign_mismatch')
    panel = doc.find(id='pills-aboutPlan')
    if panel is None:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for block in panel.select('div.row.mt-3.border.rounded-lg'):
        heading = block.find('h5')
        if heading is None:
            continue
        code_title = clean(heading.get_text(' ', strip=True))
        match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$', code_title)
        if match is None:
            raise ValueError('catalog_source_structure_changed')
        code, direction = match.groups()
        suffix = code.split('.')[1]
        row_level = {'03': 'bachelor', '05': 'specialist'}.get(suffix)
        if row_level != review['level']:
            continue
        for inner in block.select('div.col-md-11.mx-3.pl-5'):
            paragraph = inner.find('p')
            if paragraph is None or 'Форма обучения' not in paragraph.get_text():
                continue
            profile_text = clean(paragraph.get_text(' ', strip=True))
            form_match = re.search(r'Форма обучения:\s*(\S+)', profile_text)
            if form_match is None or form_match.group(1) not in TSTU_FORMS:
                raise ValueError('catalog_source_structure_changed')
            row_form = TSTU_FORMS[form_match.group(1)]
            if row_form != form:
                continue
            profile_match = re.search(r'Профиль:\s*(.*?)\.\s*Форма обучения:', profile_text)
            profile = clean(profile_match.group(1)) if profile_match else ''
            title = clean(f'{direction} — {profile}' if profile else direction)
            items = [clean(item.get_text(' ', strip=True)) for item in inner.select('ul > li')]
            budget = None
            target = special = separate = paid = 0
            for item in items:
                values = re.findall(r'(\d+) мест', item)
                if not values:
                    continue
                value = int(values[0])
                if item.startswith('Бюджет (всего)'):
                    budget = value
                elif item.startswith('Договор'):
                    paid = value
                elif 'целевая квота' in item:
                    target = value
                elif 'особая квота' in item:
                    special = value
                elif 'отдельная квота' in item:
                    separate = value
                else:
                    raise ValueError('catalog_source_structure_changed')
            if budget is None and not paid:
                continue
            source_key = f'{code}:{title}:{form}'
            if len(source_key) > 300 or len(title) > 300:
                raise ValueError('catalog_program_identity_ambiguous')
            if any(record['source_key'] == source_key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            if budget is None:
                totals = dict(paid_total=paid)
                record = _record(source_key, title, code, form, totals)
                record['funding'], record['seats'] = 'paid', paid
                _attach_place_groups(record, review, code, form, title, paid=paid)
            else:
                if special + separate + target > budget:
                    raise ValueError('catalog_source_structure_changed')
                general = budget - special - separate - target
                totals = dict(budget_total=budget, paid_total=paid,
                              special_quota=special, separate_quota=separate,
                              target_quota=target)
                record = _record(source_key, title, code, form, totals)
                if budget > 0:
                    record['funding'], record['seats'] = 'budget', budget
                elif paid > 0:
                    record['funding'], record['seats'] = 'paid', paid
                else:
                    continue
                _attach_place_groups(record, review, code, form, title,
                                     general=general, special=special,
                                     separate=separate, target=target, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['tstu-plan-2026-v1'] = tstu_plan_2026


def _ystu_kcp_rows(body, review):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_document') from error
    rows = []
    for page in pdf.pages:
        text = page.extract_text() or ''
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        current = None
        for line in lines:
            match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s+(.*)$', line)
            if match:
                if current is not None:
                    rows.append(current)
                rest = clean(match.group(2))
                total_match = re.match(r'^(.*?)\s+(\d{1,4})$', rest)
                if total_match:
                    rest, total = total_match.group(1), int(total_match.group(2))
                else:
                    total = None
                current = dict(code=match.group(1), parts=[rest], total=total)
                continue
            if current is None or line.startswith(('ИТОГО', 'ИНСТИТУТ', 'Код', 'Наименование',
                                                    'подготовки', 'Направленность', 'Контрольные',
                                                    'количество', 'ОЧНАЯ', 'ПЛАН', 'Утверждаю',
                                                    'Ректор', '_________________', '«')):
                continue
            if re.fullmatch(r'\d{1,4}', line):
                if current['total'] is None:
                    current['total'] = int(line)
                continue
            current['parts'].append(line)
        if current is not None:
            rows.append(current)
    result = []
    for row in rows:
        title = clean(' '.join(row['parts']))
        if row['total'] is None or not title:
            raise ValueError('catalog_source_structure_changed')
        result.append((row['code'], title, row['total']))
    return result


def ystu_kcp_2026(body, review):
    """Yaroslavl State Technical University's approved 2026 KCP full-time plan.

    The signed plan publishes a single budget total for every full-time
    bachelor/specialist programme and closes at the published institute and
    university totals. Quotas and paid places are not part of this KCP
    document and stay unknown; no competition groups are invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    if review['university_id'] != 'miccedu-341' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_document') from error
    text = clean(' '.join((page.extract_text() or '') for page in pdf.pages))
    if 'ПЛАН ПРИЕМА' not in text or '2026' not in text or 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    rows = _ystu_kcp_rows(body, review)
    if 'ИТОГО по всем институтам 680' not in text:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, total in rows:
        suffix = code.split('.')[1]
        level = {'03': 'bachelor', '05': 'specialist'}.get(suffix)
        if level != review['level']:
            continue
        if len(title) > 300:
            title = title[:277].rsplit(' ', 1)[0] + '…'
        source_key = f'{code}:{title[:220]}:full-time'
        if len(source_key) > 300 or any(r['source_key'] == source_key for r in records):
            continue
        record = _record(source_key, title, code, 'full-time',
                         dict(budget_total=total))
        record['funding'], record['seats'] = 'budget', total
        records.append(record)
    if not records or sum(r['seats'] for r in records) <= 0:
        raise ValueError('catalog_incomplete_document')
    if sum(row[2] for row in rows) != 680:
        raise ValueError('catalog_source_structure_changed')
    return records


PDF_EXTRACTORS['ystu-kcp-2026-v1'] = ystu_kcp_2026


LGTU_FORMS = {
    'бакалавриат-очная форма': ('bachelor', 'full-time'),
    'специалитет-очная форма': ('specialist', 'full-time'),
    'бакалавриат-очно-заочная форма': ('bachelor', 'part-time'),
    'бакалавриат-заочная форма': ('bachelor', 'extramural'),
}


def _lgtu_norm(text):
    return re.sub(r'\s*[-–—]\s*', '-', clean(text)).lower()


def _lgtu_title(value):
    value = clean(value)
    value = re.sub(r'\b\d{1,4}\b', ' ', value)
    for marker in ('Специалитет –', 'Бакалавриат –'):
        if marker in value:
            value = value[:value.index(marker)]
    return clean(value)


def lgtu_kcp_2026(body, review):
    """Lipetsk State Technical University's official 2026 budget-place plan.

    The document publishes full-time, part-time and extramural sections with
    total, general-competition, special, separate and target places. A merged
    target cell can cover several profile rows; those rows cannot be split
    without inventing a quota and are skipped. Paid places come from a separate
    document and are not mixed into this budget review.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    if review['university_id'] != 'miccedu-117' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'part-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_document') from error
    text = clean(' '.join((page.extract_text() or '') for page in pdf.pages))
    if '2026/27 учебном году' not in text or 'Бакалавриат' not in text:
        raise ValueError('catalog_campaign_mismatch')
    bands = {'total': (460, 500), 'general': (525, 560), 'special': (610, 640),
             'separate': (675, 710), 'target': (750, 785)}
    rows = []
    last_scope = None
    for page in pdf.pages:
        fragments = []

        def visit(fragment, cm, tm, font_dict, font_size):
            if fragment.strip():
                fragments.append((round(tm[5], 1), round(tm[4], 1), fragment.strip()))

        page.extract_text(visitor_text=visit)
        lines = []
        for y, x, fragment in sorted(fragments, key=lambda f: (-f[0], f[1])):
            if lines and abs(lines[-1][0] - y) <= 2.2:
                lines[-1][1].append((x, fragment))
            else:
                lines.append((y, [(x, fragment)]))
        headings = []
        codes = []
        for y, chunks in lines:
            joined = ' '.join(item for _, item in chunks)
            key = _lgtu_norm(joined)
            for prefix, scope in LGTU_FORMS.items():
                if key.startswith(prefix):
                    headings.append((y, scope))
                    break
            piece = ''.join(item for x, item in chunks if 85 <= x < 135).replace(' ', '')
            if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', piece):
                codes.append((y, piece))
        page_rows = []
        for y, code in codes:
            above = [heading for heading in headings if heading[0] >= y]
            scope = above[-1][1] if above else last_scope
            page_rows.append(dict(y=y, code=code, scope=scope, values={}, title=''))
        if headings:
            last_scope = headings[-1][1]
        page_rows.sort(key=lambda row: -row['y'])
        for index, row in enumerate(page_rows):
            lower = (page_rows[index + 1]['y'] + 5) if index + 1 < len(page_rows) else -10 ** 6
            upper = row['y'] + 8
            for key, (low, high) in bands.items():
                for yy, xx, fragment in fragments:
                    if low <= xx <= high and fragment.isdigit() and lower < yy <= upper:
                        row['values'][key] = row['values'].get(key, 0) + int(fragment)
        text_lines = [line.strip() for line in (page.extract_text() or '').splitlines() if line.strip()]
        text_codes = []
        current = None
        for line in text_lines:
            match = re.match(r'^(\d{2}\.\d{2}\.\d{2})\s*(.*)$', line)
            if match:
                current = dict(code=match.group(1), title=match.group(2))
                text_codes.append(current)
                continue
            if current is not None:
                current['title'] = f"{current['title']} {line}".strip()
        if len(text_codes) != len(page_rows):
            raise ValueError('catalog_source_structure_changed')
        for row, text_row in zip(page_rows, text_codes):
            if row['code'] != text_row['code']:
                raise ValueError('catalog_source_structure_changed')
            row['title'] = _lgtu_title(text_row['title'])
        rows.extend(page_rows)
    records = []
    for row in rows:
        scope = row['scope']
        if scope != (review['level'], form):
            continue
        values = row['values']
        total = values.get('total', 0)
        general = values.get('general', 0)
        special = values.get('special', 0)
        separate = values.get('separate', 0)
        target = values.get('target', 0)
        if total <= 0:
            continue
        if total != general + special + separate + target:
            continue
        if target != total - general - special - separate:
            continue
        title = row['title']
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f"{row['code']}:{title}:{form}"
        if len(source_key) > 300 or any(r['source_key'] == source_key for r in records):
            continue
        totals = dict(budget_total=total, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(source_key, title, row['code'], form, totals)
        record['funding'], record['seats'] = 'budget', total
        _attach_place_groups(record, review, row['code'], form, title,
                             general=general, special=special,
                             separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['lgtu-kcp-2026-v1'] = lgtu_kcp_2026


TSUTMB_FORMS = (('full-time', 'total_ft', 'paid_ft'),
                ('part-time', 'total_pt', 'paid_pt'),
                ('extramural', 'total_ext', 'paid_ext'))
TSUTMB_TITLE_STOP = ('ИТОГО', 'ИНСТИТУТ', 'информация будет', 'Ректор', 'Утверждаю')


def _tsutmb_title(text):
    return clean(re.sub(r'\b\d{1,4}\b', ' ', text))


def tsutmb_plan_2026(body, review):
    """Derzhavin Tambov State University's official 2026 place plan.

    The "without quotas" appendix publishes only the budget total and paid
    places for each programme and study form, so quota groups are not invented.
    Profile sub-rows and titles split across pages are skipped when the
    published programme identity cannot be reconstructed unambiguously.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    if review['university_id'] != 'miccedu-284' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'part-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_document') from error
    full_text = clean(' '.join((page.extract_text() or '') for page in pdf.pages))
    if '2026' not in full_text or 'без указания квот' not in full_text:
        raise ValueError('catalog_campaign_mismatch')
    bands = {'total_ft': (200, 222), 'total_pt': (240, 262), 'total_ext': (278, 296),
             'paid_ft': (718, 742), 'paid_pt': (753, 778), 'paid_ext': (788, 812)}
    code_re = re.compile(r'\b\d{2}\.\d{2}\.\d{2}\b')
    rows = []
    pending = []
    for page in pdf.pages:
        fragments = []

        def visit(fragment, cm, tm, font_dict, font_size):
            if fragment.strip():
                fragments.append((round(tm[5], 1), round(tm[4], 1), fragment.strip()))

        page.extract_text(visitor_text=visit)
        coords = []
        lines = []
        for y, x, fragment in sorted(fragments, key=lambda f: (-f[0], f[1])):
            if lines and abs(lines[-1][0] - y) <= 2.2:
                lines[-1][1].append((x, fragment))
            else:
                lines.append((y, [(x, fragment)]))
        for y, chunks in lines:
            piece = ''.join(item for x, item in chunks if 135 <= x < 195).replace(' ', '')
            if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', piece):
                continue
            values = {}
            for key, (low, high) in bands.items():
                digits = ''.join(item for xx, item in chunks
                                 if low <= xx <= high and item.isdigit())
                values[key] = int(digits) if digits else 0
            coords.append((piece, values))
        text_lines = [line.strip() for line in (page.extract_text() or '').splitlines() if line.strip()]
        first_code = next((i for i, line in enumerate(text_lines) if code_re.search(line)), None)
        if first_code is None:
            continue
        header_end = max(i for i in range(first_code) if text_lines[i].startswith('обучения'))
        data_lines = text_lines[header_end + 1:]
        if pending:
            data_lines = pending + data_lines
            pending = []
        titles = []
        buffer = []
        just_emitted = False
        in_subrows = False
        for line in data_lines:
            match = code_re.search(line)
            if match:
                titles.append((match.group(0), clean(' '.join(buffer + [line[:match.start()]]))))
                buffer = []
                just_emitted = True
                in_subrows = False
                continue
            if just_emitted:
                if line.startswith(('профиль', 'специализация')):
                    just_emitted = False
                    in_subrows = True
                    if re.search(r'\d', line):
                        in_subrows = False
                    continue
                just_emitted = False
                buffer.append(line)
                continue
            if in_subrows:
                if re.search(r'\d', line):
                    in_subrows = False
                continue
            buffer.append(line)
        if buffer:
            pending = buffer
        if len(coords) != len(titles) or [c for c, _ in coords] != [t for t, _ in titles]:
            raise ValueError('catalog_source_structure_changed')
        for (code, values), (_, title) in zip(coords, titles):
            rows.append((code, title, values))
    records = []
    for code, raw_title, values in rows:
        suffix = code.split('.')[1]
        level = {'03': 'bachelor', '05': 'specialist'}.get(suffix)
        if level != review['level']:
            continue
        title = _tsutmb_title(raw_title)
        if (not title or len(title) > 300 or any(stop in title for stop in TSUTMB_TITLE_STOP)
                or any(char.isdigit() for char in title)
                or title.startswith(('профиль', 'специализация', 'деятельности»',
                                     'тренировка»', 'образование (', 'технологиях)'))
                or title.count('профиль') + title.count('специализация') > 1
                or title.endswith(('и', 'в', 'на', 'с', 'по', 'для', 'служебной',
                                   'Спортивная', 'Педагогическое', 'профиль',
                                   'специализация', 'деятельности»', 'тренировка»'))):
            continue
        total_key = next(key for row_form, key, _ in TSUTMB_FORMS if row_form == form)
        paid_key = next(key for row_form, _, key in TSUTMB_FORMS if row_form == form)
        budget = values[total_key]
        paid = values[paid_key]
        if not budget and not paid:
            continue
        source_key = f'{code}:{title}:{form}'
        if len(source_key) > 300 or any(record['source_key'] == source_key for record in records):
            continue
        totals = dict(budget_total=budget, paid_total=paid)
        record = _record(source_key, title, code, form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        _attach_place_groups(record, review, code, form, title, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['tsutmb-plan-2026-v1'] = tsutmb_plan_2026


OREL_FORMS = {'ОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'full-time',
              'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'part-time',
              'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ': 'extramural'}
OREL_LEVELS = {'бакалавриат': 'bachelor', 'специалитет': 'specialist'}
OREL_CODE = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$')
OREL_ROW = re.compile(
    r'^(Бакалавриат|Специалитет)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)$',
    re.IGNORECASE)


def _orel_key(code, title, form):
    base = f'{code}:{title}:{form}'
    if len(base) <= 300:
        return base
    digest = hashlib.sha256(base.encode()).hexdigest()[:12]
    title = title[:300 - len(code) - len(form) - len(digest) - 3].rstrip()
    return f'{code}:{title}~{digest}:{form}'


def _orel_rows(text):
    """Head-university rows only; the PDF appends branch tables after the head lists."""
    form = None
    current = None
    rows = []
    for raw in text.splitlines():
        line = clean(raw)
        if not line:
            continue
        upper = line.upper()
        if 'ФИЛИАЛ' in upper:
            break
        if upper in OREL_FORMS:
            form = OREL_FORMS[upper]
            current = None
            continue
        match = OREL_CODE.match(line)
        if match:
            current = {'code': match.group(1), 'parts': [match.group(2)], 'form': form}
            continue
        match = OREL_ROW.match(line)
        if match and current and form:
            level = OREL_LEVELS[match.group(1).lower()]
            numbers = [int(value) for value in match.groups()[1:]]
            budget, target, special, separate, paid, paid_foreign, total = numbers
            if budget + paid != total:
                raise ValueError('catalog_source_structure_changed')
            if target + special + separate > budget:
                raise ValueError('catalog_source_structure_changed')
            title = clean(' '.join(current['parts'])).removeprefix('направленность (профиль): ')
            if not title:
                raise ValueError('catalog_program_identity_ambiguous')
            if len(title) > 300:
                title = title[:299].rstrip() + '…'
            rows.append({'code': current['code'], 'title': title, 'level': level,
                         'form': form, 'budget': budget, 'target': target, 'special': special,
                         'separate': separate, 'paid': paid, 'paid_foreign': paid_foreign,
                         'general': budget - target - special - separate})
            current = None
            continue
        if current:
            current['parts'].append(line)
    if not rows:
        raise ValueError('catalog_incomplete_document')
    return rows


def orel_plan_2026(body, review):
    """Orel State University's official 2026 head-university admission plan.

    The PDF gives budget total, target, special and separate quotas, paid total
    and paid places for foreign citizens for each level and study form. Branch
    tables follow the head-university tables and are not part of this review.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-191' or review['level'] not in ('bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in OREL_FORMS.values():
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or not pdf.pages:
        raise ValueError('catalog_source_structure_changed')
    text = '\n'.join(page.extract_text() or '' for page in pdf.pages)
    if ('Орловский государственный университет' not in text or 'в 2026 году' not in text
            or 'программы бакалавриата и программы специалитета' not in text):
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for row in _orel_rows(text):
        if row['level'] != review['level'] or row['form'] != form:
            continue
        key = _orel_key(row['code'], row['title'], form)
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=row['budget'], paid_total=row['paid'],
                      target_quota=row['target'], special_quota=row['special'],
                      separate_quota=row['separate'], paid_foreign=row['paid_foreign'])
        record = _record(key, row['title'], row['code'], form, totals)
        if row['budget'] > 0:
            record['funding'], record['seats'] = 'budget', row['budget']
        elif row['paid'] > 0:
            record['funding'], record['seats'] = 'paid', row['paid']
        else:
            continue
        _attach_place_groups(record, review, row['code'], form, row['title'],
                             general=row['general'], special=row['special'],
                             separate=row['separate'], target=row['target'], paid=row['paid'])
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    if [item['source_key'] for item in review['selection']] != [record['source_key'] for record in records]:
        raise ValueError('catalog_review_facts_mismatch')
    return records


PDF_EXTRACTORS['orel-plan-2026-v1'] = orel_plan_2026


NOVGU_FORMS = {'full-time': 0, 'part-time': 1, 'extramural': 2}
NOVGU_LEVELS = {'03': 'bachelor', '05': 'specialist'}
NOVGU_COLUMNS = [350.4, 401.1, 453.0, 505.0, 552.2,
                 598.1, 643.7, 695.7, 752.5, 801.3,
                 840.3, 886.4, 938.4, 990.4, 1042.4]


def _novgu_key(code, title, form):
    base = f'{code}:{title}:{form}'
    if len(base) <= 300:
        return base
    digest = hashlib.sha256(base.encode()).hexdigest()[:12]
    title = title[:300 - len(code) - len(form) - len(digest) - 3].rstrip()
    return f'{code}:{title}~{digest}:{form}'


def _novgu_values(cells):
    values = [0] * len(NOVGU_COLUMNS)
    for x, text in cells:
        tokens = text.split()
        if not tokens or not all(re.fullmatch(r'\d+', token) for token in tokens):
            continue
        start = min(range(len(NOVGU_COLUMNS)), key=lambda index: abs(NOVGU_COLUMNS[index] - x))
        if abs(NOVGU_COLUMNS[start] - x) > 25:
            continue
        for offset, token in enumerate(tokens):
            if start + offset < len(values):
                values[start + offset] = int(token)
    return values


def _novgu_rows(body):
    """Budget place rows from the 2026 conditions PDF; paid places are absent by design."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or not pdf.pages:
        raise ValueError('catalog_source_structure_changed')
    text = clean('\n'.join(page.extract_text() or '' for page in pdf.pages))
    if '2026' not in text or 'КОЛИЧЕСТВО МЕСТ' not in text:
        raise ValueError('catalog_campaign_mismatch')
    rows = []
    code = None
    parts = []
    for page in pdf.pages:
        fragments = []

        def visit(value, cm, tm, font_dict, font_size):
            value = value.strip()
            if value:
                fragments.append((round(tm[4], 1), round(tm[5], 1), value))

        page.extract_text(visitor_text=visit)
        lines = {}
        for x, y, value in fragments:
            lines.setdefault(round(y), []).append((x, value))
        for y in sorted(lines):
            cells = sorted(lines[y])
            code_cells = [(x, value) for x, value in cells if x < 100 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value)]
            if code_cells:
                code = code_cells[0][1]
                parts = [value for x, value in cells if 100 <= x < 330]
            elif code is None:
                continue
            parts.extend(value for x, value in cells if 100 <= x < 330)
            values = _novgu_values(cells)
            if any(values) and parts:
                rows.append({'code': code, 'title': clean(' '.join(parts)), 'values': values})
                parts = []
    # The final numeric row is the document's own total. Validate it before removing it.
    if len(rows) < 2:
        raise ValueError('catalog_incomplete_document')
    total = rows[-1]['values']
    sums = [sum(row['values'][index] for row in rows[:-1]) for index in range(15)]
    if total == sums:
        rows.pop()
    else:
        raise ValueError('catalog_source_structure_changed')
    return rows


def novgu_conditions_2026(body, review):
    """Novgorod State University's official 2026 budget and quota conditions.

    The PDF publishes KCP, special, separate and target quotas plus the general
    competition for each form. Paid/contract places are published separately and
    are not guessed here; every row closes to KCP = quotas + general competition.
    """
    if review['university_id'] != 'miccedu-173' or review['level'] not in NOVGU_LEVELS.values():
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in NOVGU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    for row in _novgu_rows(body):
        if row['code'].split('.')[1] not in NOVGU_LEVELS:
            continue
        if NOVGU_LEVELS[row['code'].split('.')[1]] != review['level']:
            continue
        offset = NOVGU_FORMS[form] * 5
        budget, special, separate, target, general = row['values'][offset:offset + 5]
        if budget <= 0:
            continue
        if budget != special + separate + target + general:
            raise ValueError('catalog_source_structure_changed')
        title = row['title']
        if len(title) > 300:
            title = title[:299].rstrip() + '…'
        key = _novgu_key(row['code'], title, form)
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, target_quota=target,
                      special_quota=special, separate_quota=separate)
        record = _record(key, title, row['code'], form, totals)
        record['funding'], record['seats'] = 'budget', budget
        _attach_place_groups(record, review, row['code'], form, title,
                             general=general, special=special, separate=separate,
                             target=target, paid=0)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    if [item['source_key'] for item in review['selection']] != [record['source_key'] for record in records]:
        raise ValueError('catalog_review_facts_mismatch')
    return records


PDF_EXTRACTORS['novgu-conditions-2026-v1'] = novgu_conditions_2026


KOSTROMA_FORMS = {'full-time': 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ',
                  'part-time': 'ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ',
                  'extramural': 'ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ'}
KOSTROMA_LEVELS = {'03': 'bachelor', '05': 'specialist'}
KOSTROMA_TOTAL = {'full-time': (716, 80, 194, 80, 455),
                  'part-time': (35,),
                  'extramural': (110, 13, 6, 13, 240)}
KOSTROMA_EXPECTED = {
    ('bachelor', 'full-time'): (36, 658, 430, 73, 182, 73),
    ('specialist', 'full-time'): (1, 0, 25, 0, 0, 0),
    ('bachelor', 'part-time'): (1, 0, 35, 0, 0, 0),
    ('bachelor', 'extramural'): (12, 110, 212, 13, 6, 13),
    ('specialist', 'extramural'): (1, 0, 28, 0, 0, 0),
}
KOSTROMA_VALUE = r'(\d{1,4}|[-–—])'
KOSTROMA_ROW5 = re.compile(
    r'^(?:(.*?)\s+)?' + r'\s+'.join([KOSTROMA_VALUE] * 5) + r'\s*$')
KOSTROMA_ROW1 = re.compile(r'^(?:(.*?)\s+)?' + KOSTROMA_VALUE + r'\s*$')
KOSTROMA_CODE = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\b')


def _kostroma_number(value):
    return 0 if value in ('-', '–', '—') else int(value)


def _kostroma_title(value):
    # Line breaks split hyphenated words; only join letters around the dash.
    value = re.sub(r'(?<=[А-Яа-яA-Za-z])\s*-\s*(?=[А-Яа-яA-Za-z])', '-', value)
    return clean(value)


def _kostroma_key(code, title, form):
    base = f'{code}:{title}:{form}'
    if len(base) <= 300:
        return base
    digest = hashlib.sha256(base.encode()).hexdigest()[:12]
    title = title[:300 - len(code) - len(form) - len(digest) - 3].rstrip()
    return f'{code}:{title}~{digest}:{form}'


def _kostroma_rows(pdf, form):
    """Programme rows from the 2026 head-university KCP tables.

    Each PDF is a single study form; the part-time document publishes only paid
    places. Rows whose budget is aggregated in an enlarged-group row (``xx.xx.00``)
    keep only their published paid places, and the group total itself is not
    copied to a programme.
    """
    marker = KOSTROMA_FORMS[form]
    pages = []
    for page in pdf.pages:
        text = page.extract_text() or ''
        if 'детализации целевой квоты' in text:
            continue
        if 'Количество мест для приема на обучение' in text:
            pages.append(text)
    text = '\n'.join(pages)
    if (marker not in text or 'Костромской государственный университет' not in text
            or '2026/2027' not in text):
        raise ValueError('catalog_campaign_mismatch')
    row_pattern = KOSTROMA_ROW1 if form == 'part-time' else KOSTROMA_ROW5
    total = None
    for line in text.splitlines():
        line = clean(line)
        if line.startswith('ВСЕГО ПО'):
            match = row_pattern.match(line)
            if not match:
                raise ValueError('catalog_source_structure_changed')
            total = tuple(_kostroma_number(value) for value in match.groups()[1:])
            break
    if total is None or total != KOSTROMA_TOTAL[form]:
        raise ValueError('catalog_source_structure_changed')
    rows = []
    for page_text in pages:
        code = None
        parts = []
        for raw in page_text.splitlines():
            line = clean(raw)
            if not line:
                continue
            if line.startswith(('ИНСТИТУТ', 'ВСЕГО ПО', 'ЮРИДИЧЕСКИЙ ИНСТИТУТ')):
                code = None
                parts = []
                continue
            match = KOSTROMA_CODE.match(line)
            if match:
                code = match.group(1)
                rest = clean(line[match.end():])
                parts = []
                if rest:
                    inline = row_pattern.match(rest)
                    if inline:
                        rows.append({'code': code, 'title': inline.group(1) or '',
                                     'values': [_kostroma_number(value)
                                                for value in inline.groups()[1:]]})
                    else:
                        parts = [rest]
                continue
            if code is None:
                continue
            match = row_pattern.match(line)
            if match:
                prefix = match.group(1) or ''
                rows.append({'code': code,
                             'title': ' '.join(parts + ([prefix] if prefix else [])),
                             'values': [_kostroma_number(value)
                                        for value in match.groups()[1:]]})
                parts = []
                continue
            if re.fullmatch(r'[\d\s\-–—]+', line):
                continue
            parts.append(line)
    return rows, total


def kostroma_plan_2026(body, review):
    """Kostroma State University's official 2026 head-university place plan.

    The tables publish budget, special-rights, target and separate quotas plus
    paid places. Enlarged-group rows (``15.03.00`` and ``38.03.00``) aggregate
    the budget of several programmes; only the explicitly published paid places
    of those programmes are retained, so those budget seats are not published
    here. Multi-profile rows are kept as separate programme identities.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-104' or review['level'] not in KOSTROMA_LEVELS.values():
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in KOSTROMA_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or not pdf.pages:
        raise ValueError('catalog_source_structure_changed')
    rows, total = _kostroma_rows(pdf, form)
    records = []
    for row in rows:
        if row['code'].split('.')[1] not in KOSTROMA_LEVELS:
            continue
        if KOSTROMA_LEVELS[row['code'].split('.')[1]] != review['level']:
            continue
        if form == 'part-time':
            budget = special = target = separate = 0
            paid = row['values'][0]
        else:
            budget, special, target, separate, paid = row['values']
        if not budget and not paid:
            continue
        if budget < special + target + separate:
            raise ValueError('catalog_source_structure_changed')
        title = _kostroma_title(row['title'])
        if not title:
            raise ValueError('catalog_program_identity_ambiguous')
        key = _kostroma_key(row['code'], title, form)
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        if budget:
            totals = dict(budget_total=budget, special_quota=special,
                          target_quota=target, separate_quota=separate,
                          paid_total=paid)
            record = _record(key, title, row['code'], form, totals)
            record['funding'], record['seats'] = 'budget', budget
            _attach_place_groups(record, review, row['code'], form, title,
                                 general=budget - special - target - separate,
                                 special=special, separate=separate,
                                 target=target, paid=paid)
        else:
            totals = dict(paid_total=paid)
            record = _record(key, title, row['code'], form, totals)
            record['funding'], record['seats'] = 'paid', paid
            _attach_place_groups(record, review, row['code'], form, title, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    expected = KOSTROMA_EXPECTED.get((review['level'], form))
    actual = (len(records),
              sum((record['admission_totals'] or {}).get('budget_total') or 0
                  for record in records),
              sum((record['admission_totals'] or {}).get('paid_total') or 0
                  for record in records),
              sum((record['admission_totals'] or {}).get('special_quota') or 0
                  for record in records),
              sum((record['admission_totals'] or {}).get('target_quota') or 0
                  for record in records),
              sum((record['admission_totals'] or {}).get('separate_quota') or 0
                  for record in records))
    if expected != actual:
        raise ValueError('catalog_source_structure_changed')
    if [item['source_key'] for item in review['selection']] != [record['source_key'] for record in records]:
        raise ValueError('catalog_review_facts_mismatch')
    return records


PDF_EXTRACTORS['kostroma-plan-2026-v1'] = kostroma_plan_2026


PSU_CODE = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s+(.*)$')
PSU_NUMBERS = re.compile(r'((?:\d{1,4}|[–-])(?:\s+(?:\d{1,4}|[–-])){5})\s*$')
PSU_EXPECTED_ROWS = 68
PSU_EXPECTED_SUMS = (1717, 195, 219, 60, 821, 288)


def _psu_text(value):
    value = re.sub(r'(?<=[А-Яа-яA-Za-z])\s*-\s*(?=[А-Яа-яA-Za-z])', '-', value)
    return clean(value)


def _psu_rows(pdf):
    rows = []
    current = None
    stopped = False
    for page in pdf.pages:
        if stopped:
            break
        for raw in (page.extract_text() or '').splitlines():
            line = clean(raw)
            if not line:
                continue
            if line.startswith('ВСЕГО по университету:'):
                stopped = True
                break
            found = PSU_CODE.match(line)
            if found:
                if current:
                    rows.append(current)
                rest = found.group(2)
                numbers = PSU_NUMBERS.search(rest)
                if numbers:
                    values = [0 if token in ('–', '-') else int(token)
                              for token in numbers.group(1).split()]
                    title = rest[:numbers.start()].strip()
                    rows.append({'code': found.group(1),
                                 'parts': [title] if title else [],
                                 'numbers': values})
                    current = None
                else:
                    current = {'code': found.group(1),
                               'parts': [rest] if rest else [],
                               'numbers': None}
                continue
            if current:
                numbers = PSU_NUMBERS.search(line)
                if numbers:
                    values = [0 if token in ('–', '-') else int(token)
                              for token in numbers.group(1).split()]
                    before = line[:numbers.start()].strip()
                    if before:
                        current['parts'].append(before)
                    current['numbers'] = values
                    rows.append(current)
                    current = None
                else:
                    current['parts'].append(line)
    if current:
        rows.append(current)
    for row in rows:
        row['title'] = _psu_text(clean(' '.join(row['parts'])))
    return rows


def psu_kcp_2026(body, review):
    """Perm State University's official 2026 bachelor/specialist KCP appendix.

    The appendix publishes full-time budget places, special, separate and target
    quotas, full-time contract places and extramural contract places. The SGP I
    branch table after the head-university total is excluded. The published
    university total is larger than the sum of the listed programme rows; the
    unallocated remainder is named in review_method and is not invented.
    """
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if review['university_id'] != 'miccedu-198' or review['level'] not in (
            'bachelor', 'specialist'):
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in ('full-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
    except PyPdfError as error:
        raise ValueError('catalog_invalid_pdf') from error
    if pdf.is_encrypted or len(pdf.pages) != 10:
        raise ValueError('catalog_source_structure_changed')
    rows = _psu_rows(pdf)
    if (len(rows) != PSU_EXPECTED_ROWS
            or any(row['numbers'] is None for row in rows)):
        raise ValueError('catalog_source_structure_changed')
    sums = tuple(sum(row['numbers'][index] for row in rows) for index in range(6))
    if sums != PSU_EXPECTED_SUMS:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows:
        if row['code'].split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
            continue
        numbers = row['numbers']
        if form == 'full-time':
            budget, special, separate, target, paid = numbers[:5]
            if not budget and not paid:
                continue
            general = budget - special - separate - target
            if general < 0:
                raise ValueError('catalog_source_structure_changed')
            totals = dict(budget_total=budget, paid_total=paid,
                          special_quota=special, separate_quota=separate,
                          target_quota=target)
        else:
            budget = special = separate = target = general = 0
            paid = numbers[5]
            if not paid:
                continue
            totals = dict(paid_total=paid)
        title = row['title']
        if not title or len(title) > 300:
            raise ValueError('catalog_program_identity_ambiguous')
        source_key = f"{row['code']}:{title}:{form}"
        if len(source_key) > 300 or any(
                record['source_key'] == source_key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        record = _record(source_key, title, row['code'], form, totals)
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        _attach_place_groups(record, review, row['code'], form, title,
                             general=general, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['psu-kcp-2026-v1'] = psu_kcp_2026


BURYAT_BSU_LEVELS = {'bachelor': '03', 'specialist': '05'}
BURYAT_BSU_FORMS = {'full-time': (1, 'ОЧНАЯ ФОРМА ОБУЧЕНИЯ'),
                    'part-time': (2, 'ОЧНО-ЗАОЧНАЯ ФОРМА'),
                    'extramural': (3, 'ЗАОЧНАЯ ФОРМА')}
BURYAT_BSU_CODE = re.compile(r'^(\d{2}\.\d{2}\.\d{2})\s+(.+)$')
BURYAT_BSU_EXPECTED = {
    ('bachelor', 'full-time'): (50, 820, 95, 127, 95, 749, 185),
    ('bachelor', 'part-time'): (7, 0, 0, 0, 0, 145, 7),
    ('bachelor', 'extramural'): (10, 64, 8, 0, 8, 277, 19),
    ('specialist', 'full-time'): (5, 150, 15, 25, 15, 235, 12),
}


def _buryat_bsu_places(value):
    value = clean(value)
    if value in ('', '-', '—'):
        return 0
    if not re.fullmatch(r'\d{1,6}', value):
        return None
    return int(value)


def buryat_bsu_plan_2026(doc, review):
    """Buryat State University's official 2026 head-university place plan.

    The page publishes one row per programme and study form. Columns are the
    2025 passing score, budget total, special, target and separate quotas,
    contract places and the republic-funded contract column. The additional
    set for foreign citizens is outside the main KCP. Budget places close to
    the three quotas plus the general-competition remainder; contract places
    become paid groups. The page states no university total, so the extractor
    checks every row and a stable per-block total.
    """
    if review['university_id'] != 'miccedu-27' or review['level'] not in BURYAT_BSU_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in BURYAT_BSU_FORMS:
        raise ValueError('catalog_university_scope_mismatch')
    table_index, marker = BURYAT_BSU_FORMS[form]
    tables = doc.find_all('table')
    if len(tables) != 4:
        raise ValueError('catalog_source_structure_changed')
    if table_index >= len(tables):
        raise ValueError('catalog_source_structure_changed')
    heading = tables[table_index].find_previous(
        string=lambda value: value and marker in value.upper())
    if heading is None:
        raise ValueError('catalog_campaign_mismatch')
    suffix = BURYAT_BSU_LEVELS[review['level']]
    records = []
    current = None
    for tr in tables[table_index].find_all('tr'):
        cells = [clean(cell.get_text(' ', strip=True))
                 for cell in tr.find_all(['td', 'th'], recursive=False)]
        if len(cells) == 1:
            match = BURYAT_BSU_CODE.match(cells[0])
            if match:
                current = (match.group(1), clean(re.sub(r'\s*\(срок обучения.*$', '',
                                                         match.group(2))))
            continue
        if len(cells) < 8:
            continue
        match = BURYAT_BSU_CODE.match(cells[0])
        if match:
            code = match.group(1)
            direction = clean(re.sub(r'\s*\(срок обучения.*$', '', match.group(2)))
            program = clean(cells[1])
            values = cells[2:]
            current = (code, direction)
        else:
            if current is None:
                continue
            code, direction = current
            program = clean(cells[0])
            values = cells[1:]
        if len(values) == 10:
            budget, special, target, separate, contract, republic = [
                _buryat_bsu_places(value) for value in values[3:9]]
        elif len(values) == 9:
            budget, special, target, separate, contract = [
                _buryat_bsu_places(value) for value in values[3:8]]
            republic = 0
        elif len(values) == 8:
            budget, special, target, separate, contract, republic = [
                _buryat_bsu_places(value) for value in values[1:7]]
        else:
            continue
        if None in (budget, special, target, separate, contract, republic):
            continue
        if code.split('.')[1] != suffix:
            continue
        if budget < special + target + separate:
            raise ValueError('catalog_source_structure_changed')
        paid = contract + republic
        if not budget and not paid:
            continue
        title = direction if not program or program == direction else clean(
            f'{direction}: {program}')
        if len(title) > 300:
            title = title[:299].rstrip() + '…'
        key = f'{code}:{title}:{form}'
        if len(key) > 300:
            overflow = len(key) - 300
            title = title[:max(1, len(title) - overflow - 1)].rstrip() + '…'
            key = f'{code}:{title}:{form}'
        if (not title or len(title) > 300 or len(key) > 300
                or any(record['source_key'] == key for record in records)):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=budget, paid_total=paid,
                      special_quota=special, separate_quota=separate,
                      target_quota=target)
        record = _record(key, title, code, form, totals)
        if budget:
            record['funding'], record['seats'] = 'budget', budget
        else:
            record['funding'], record['seats'] = 'paid', paid
        _attach_place_groups(record, review, code, form, title,
                             general=budget - special - target - separate,
                             special=special, separate=separate,
                             target=target, paid=paid)
        records.append(record)
    expected = BURYAT_BSU_EXPECTED.get((review['level'], form))
    if expected is None:
        raise ValueError('catalog_incomplete_document')
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['buryat-bsu-plan-2026-v1'] = buryat_bsu_plan_2026


TOGU_FORMS = {'full-time': 'full-time', 'part-time': 'part-time',
              'extramural': 'extramural'}
TOGU_LEVELS = {'(Б)': 'bachelor', '(С)': 'specialist'}
TOGU_MARKERS = re.compile(r'\s*\((?:ТЗВ|ЗВ|Р)\)\s*$')


def _togu_key(code, title, form):
    base = f'{code}:{title}:{form}'
    if len(base) <= 300:
        return base
    digest = hashlib.sha256(base.encode()).hexdigest()[:12]
    title = title[:300 - len(code) - len(form) - len(digest) - 3].rstrip()
    return f'{code}:{title}~{digest}:{form}'


def _togu_target(cell):
    lines = [line.strip() for line in cell.get_text('\n', strip=True).splitlines() if line.strip()]
    if not lines:
        raise ValueError('catalog_source_structure_changed')
    values = [int(match.group(1)) for line in lines
              for match in [re.match(r'^(\d+)\s*[-–—]', line)] if match]
    if values:
        return sum(values)
    if len(lines) == 1 and re.fullmatch(r'\d+', lines[0]):
        return int(lines[0])
    raise ValueError('catalog_source_structure_changed')


def _togu_paid(text):
    if text in ('-', '–', '—'):
        return 0
    match = re.search(r'(\d+)', text)
    if match is None:
        raise ValueError('catalog_source_structure_changed')
    return int(match.group(1))


FRIEND_B_LEVEL_CODES = {'bachelor': '03', 'specialist': '05'}
SUSU_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time', 'заочная': 'extramural'}
SUSU_HEADER = (
    'Направление / Специальность', 'Наименование образовательной программы',
    'Форма обучения', 'Всего бюджет', 'Основные места', 'Особая квота',
    'Отдельная квота', 'Целевая квота', 'Всего контракт',
)
CFUV_HEADERS = (
    ('Шифр направления подготовки/специальности', 'Направление подготовки/специальность',
     'План приема по программам бакалавриата и специалитета на 2026/2027 учебный год'),
    ('Очная форма', 'Заочная форма', 'Очно-заочная форма'),
    ('Всего КЦП', 'Из них', 'Коммерческие места', 'Всего КЦП', 'Из них',
     'Коммерческие места', 'Коммерческие места'),
    ('Отдельная квота', 'Особая квота', 'Целевая квота', 'Детализация',
     'Отдельная квота', 'Особа я квота', 'Целевая квота', 'Детализация'),
)


def _friend_b_cells(row):
    return tuple(clean(cell.get_text(' ', strip=True))
                 for cell in row.find_all(['td', 'th'], recursive=False))


def _friend_b_scope(review, university_id):
    if review['university_id'] != university_id or review['year'] != 2026:
        raise ValueError('catalog_university_scope_mismatch')
    if review['level'] not in FRIEND_B_LEVEL_CODES or review['study_form'] not in SUSU_FORMS.values():
        raise ValueError('catalog_university_scope_mismatch')
    return FRIEND_B_LEVEL_CODES[review['level']], review['study_form']


def _friend_b_number(value):
    if value in ('', '–', '—'):
        return None
    if not re.fullmatch(r'[0-9]{1,6}', value):
        raise ValueError('catalog_invalid_places')
    return int(value)


def _friend_b_program(code, title, form, budget, paid, separate, special, target):
    key = f'{code}:{form}:{canonical_hash(title)[:20]}'
    totals = dict(budget_total=budget, paid_total=paid, separate_quota=separate,
                  special_quota=special, target_quota=target)
    return _record(key, title, code, form, totals)


def susu_places_2026(doc, review):
    level_code, form = _friend_b_scope(review, 'miccedu-336')
    heading = doc.find('h1')
    if not heading or clean(heading.get_text(' ', strip=True)) != 'Контрольные цифры приема на 2026/27 учебный год':
        raise ValueError('catalog_campaign_mismatch')
    tables = [table for table in doc.find_all('table')
              if (heading := table.find_previous('h2'))
              and clean(heading.get_text(' ', strip=True)) == 'Бакалавриат и специалитет']
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    header, *rows = map(_friend_b_cells, tables[0].find_all('tr'))
    if header != SUSU_HEADER:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows:
        if len(row) != 9:
            raise ValueError('catalog_source_structure_changed')
        direction, title, form_label, *places = row
        code, _, direction_name = direction.partition(' ')
        if (not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code)
                or not direction_name or not title or form_label not in SUSU_FORMS):
            raise ValueError('catalog_source_structure_changed')
        if code.split('.')[1] != level_code or SUSU_FORMS[form_label] != form:
            continue
        budget, general, special, separate, target, paid = map(_friend_b_number, places)
        if budget is None or general is None or budget != sum(
                value for value in (general, special, separate, target) if value is not None):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def cfuv_places_2026(doc, review):
    level_code, form = _friend_b_scope(review, 'miccedu-113416')
    table = doc.find('table', id='cfuv')
    heading = table.find_previous(['h2', 'h3', 'h4']) if table else None
    campus = table.find_previous(string=re.compile(r'головная организация')) if table else None
    if (not heading or '2026/2027' not in heading.get_text()
            or not campus or 'г. Симферополь' not in campus):
        raise ValueError('catalog_university_scope_mismatch')
    rows = list(map(_friend_b_cells, table.find_all('tr')))
    if tuple(rows[:4]) != CFUV_HEADERS:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows[4:]:
        if len(row) != 15 or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', row[0]) or not row[1]:
            raise ValueError('catalog_source_structure_changed')
        code, title = row[:2]
        if code.split('.')[1] != level_code:
            continue
        if form == 'part-time':
            published = ('', '', '', '', row[14])
        else:
            start = 2 if form == 'full-time' else 8
            published = (*row[start:start + 4], row[start + 5])
        # Footnoted places have conditions the catalogue cannot represent.
        if any('*' in value for value in published):
            continue
        budget, separate, special, target, paid = map(_friend_b_number, published)
        quotas = sum(value for value in (separate, special, target) if value is not None)
        if (budget is not None and quotas > budget) or (budget is None and quotas):
            continue
        if not (budget or paid):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['susu-places-2026-v1'] = susu_places_2026
EXTRACTORS['cfuv-places-2026-v1'] = cfuv_places_2026


NOSU_PLACE_HEADER = ('Код', 'Наименование НП, специальности', 'КЦП', 'Коммерческий прием')
NOSU_QUOTA_HEADER = ('ВСЕГО', 'основной конкурс', 'целевая квота', 'особая квота', 'отдельная квота')
NOSU_FORMS = ('full-time', 'part-time', 'extramural')


def _nosu_programme_rows(table, width):
    """Expand the shared code cell for programmes presented on several rows."""
    records = {}
    code = None
    remaining = 0
    for row in table.find_all('tr')[2:]:
        cells = row.find_all(['td', 'th'], recursive=False)
        values = _friend_b_cells(row)
        if not values or values[0] == 'ИТОГО':
            continue
        if cells[0].get('colspan') in ('2', str(width)) and 'профили:' in values[0]:
            continue
        if remaining:
            values = (code, *values)
            remaining -= 1
        else:
            code = values[0]
            span = cells[0].get('rowspan', '1')
            if not re.fullmatch(r'[1-9][0-9]?', span):
                raise ValueError('catalog_source_structure_changed')
            remaining = int(span) - 1
        if len(values) != width or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code):
            raise ValueError('catalog_source_structure_changed')
        key = (code, values[1])
        if not values[1] or key in records:
            raise ValueError('catalog_program_identity_ambiguous')
        records[key] = values[2:]
    if remaining:
        raise ValueError('catalog_source_structure_changed')
    return records


def nosu_places_2026(doc, review):
    level_code, form = _friend_b_scope(review, 'miccedu-267')
    level_label = 'бакалавриата' if level_code == '03' else 'специалитета'
    candidates = []
    for table in doc.find_all('table'):
        heading = table.find_previous(['h2', 'h3', 'h4', 'h5'])
        if heading:
            text = clean(heading.get_text(' ', strip=True))
            if f'по программам {level_label} на 2026/2027 учебный год' in text:
                candidates.append(table)
    if len(candidates) != 1:
        raise ValueError('catalog_campaign_mismatch')
    table, = candidates
    quota_table = table.find_next('table')
    place_head = list(map(_friend_b_cells, table.find_all('tr', limit=2)))
    quota_head = list(map(_friend_b_cells, quota_table.find_all('tr', limit=2))) if quota_table else []
    if (place_head != [NOSU_PLACE_HEADER, ('ОФО', 'ОЗФО', 'ЗФО') * 2]
            or quota_head != [('НАПРАВЛЕНИЯ ПОДГОТОВКИ', 'ОФО'), NOSU_QUOTA_HEADER]):
        raise ValueError('catalog_source_structure_changed')
    places = _nosu_programme_rows(table, 8)
    quotas = _nosu_programme_rows(quota_table, 7)
    if places.keys() != quotas.keys():
        raise ValueError('catalog_source_structure_changed')
    records = []
    index = NOSU_FORMS.index(form)
    for (code, title), values in places.items():
        if code.split('.')[1] != level_code:
            raise ValueError('catalog_source_structure_changed')
        budget, paid = map(_friend_b_number, (values[index], values[index + 3]))
        if not (budget or paid):
            continue
        general = separate = special = target = None
        if form == 'full-time':
            total_text, general_text, target_text, special_text, separate_text = quotas[code, title]
            target_match = re.fullmatch(r'(\d+) Субъект РФ, на территории которого будет осуществляться трудовая деятельность .+', target_text)
            if target_match:
                target_text = target_match[1]
            total, general, target, special, separate = map(
                _friend_b_number, (total_text, general_text, target_text, special_text, separate_text))
            if total != budget or (budget is not None and budget != sum(
                    value for value in (general, separate, special, target) if value is not None)):
                continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['nosu-places-2026-v1'] = nosu_places_2026


DGU_PLACE_COLUMNS = ((379, 389), (469, 478), (568, 578), (668, 677), (748, 766))


def _dgu_direction_rows(page):
    fragments = []

    def collect(text, _matrix, coordinates, _font, _size):
        if text.strip():
            fragments.append((coordinates[4], coordinates[5], clean(text)))

    page.extract_text(visitor_text=collect)
    for index, (x, y, code) in enumerate(fragments):
        if not (40 <= x <= 46 and re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code)):
            continue
        title = []
        columns = [[] for _ in DGU_PLACE_COLUMNS]
        for x, row_y, text in fragments[index + 1:]:
            if 90 <= x < 355 and abs(row_y - y) <= 14 and not any(columns):
                if re.match(r'профиль|специализация', text, re.IGNORECASE):
                    break
                title.append(text)
                continue
            if abs(row_y - y) > 2:
                break
            matches = [i for i, (start, end) in enumerate(DGU_PLACE_COLUMNS) if start <= x <= end]
            if len(matches) != 1 or not re.fullmatch(r'[0-9]{1,6}', text):
                break
            columns[matches[0]].append((x, text))
        if not title or not any(columns):
            raise ValueError('catalog_source_structure_changed')
        values = []
        for parts in columns:
            if len(parts) > 1 and (len(parts) != 2 or not 0 < parts[1][0] - parts[0][0] < 8):
                raise ValueError('catalog_source_structure_changed')
            values.append(_friend_b_number(''.join(text for _, text in parts)))
        yield code, re.sub(r'\s+-', '-', ' '.join(title)), values


def dgu_full_time_places_2026(body, review):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    level_code, form = _friend_b_scope(review, 'miccedu-64')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    try:
        pdf = PdfReader(BytesIO(body), strict=True)
        if len(pdf.pages) != 4:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text(extraction_mode='layout').split('01.03.01', 1)[0])
    except PdfReadError as error:
        raise ValueError('catalog_invalid_document') from error
    if not all(marker in header for marker in (
        'В 2026-2027 УЧ.Г.', 'форма обучения – очная', 'Бюджет',
        'целевая квота', 'отдельная квота', 'особая квота', 'контракт',
    )):
        raise ValueError('catalog_campaign_mismatch')
    records = []
    for page in pdf.pages:
        for code, title, values in _dgu_direction_rows(page):
            if code.split('.')[1] != level_code:
                continue
            budget, target, separate, special, paid = values
            quotas = sum(value for value in (target, separate, special) if value is not None)
            if quotas > (budget or 0) or not (budget or paid):
                continue
            record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
            _attach_place_groups(record, review, code, form, title, target=target,
                                 separate=separate, special=special, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['dgu-full-time-places-2026-v1'] = dgu_full_time_places_2026


def _friend_b_pdf_rows(page, width):
    tables = page.extract_tables()
    if len(tables) != 1 or any(len(row) != width for row in tables[0]):
        raise ValueError('catalog_source_structure_changed')
    return [tuple(clean(cell or '') for cell in row) for row in tables[0]]


def kpfu_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-1519')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 16 or 'на 2026/27 учебный год' not in pdf.pages[0].extract_text():
            raise ValueError('catalog_campaign_mismatch')
        pages = [_friend_b_pdf_rows(page, 21) for page in pdf.pages[:10]]
        if pages[0][2] != tuple(map(str, range(1, 22))):
            raise ValueError('catalog_source_structure_changed')
        rows = [row for page in pages for row in page]
        branch_markers = [i for i, row in enumerate(rows)
                          if row[0].startswith('Елабужский институт (филиал)') and not any(row[1:])]
        if len(branch_markers) != 1:
            raise ValueError('catalog_university_scope_mismatch')
        rows = rows[3:branch_markers[0]]
        candidates = []
        for row in rows:
            if row[0].startswith(('Институт ', 'Химический институт ', 'Юридический факультет')) and not any(row[1:]):
                continue
            code, direction, profile, level = row[:4]
            if (not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code)
                    or not direction or not profile or row[7] not in SUSU_FORMS
                    or level != {'03': 'бакалавриат', '05': 'специалитет'}[code[3:5]]):
                raise ValueError('catalog_source_structure_changed')
            if code[3:5] == level_code and SUSU_FORMS[row[7]] == form:
                candidates.append(row)
        duplicates = Counter((row[0], row[2]) for row in candidates)
        for row in candidates:
            code, title = row[0], row[2]
            # The source contains repeated same-form profiles with different seat plans.
            if duplicates[code, title] != 1 or len(title) > 280:
                continue
            budget, special, separate, target, paid = (
                _friend_b_number(value) if value not in ('х', 'x') else None for value in row[14:19])
            if sum(value or 0 for value in (special, separate, target)) > (budget or 0):
                continue
            if not (budget or paid):
                continue
            record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
            _attach_place_groups(record, review, code, form, title, special=special,
                                 separate=separate, target=target, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


SSAU_HEADER = (
    'Код НП/С или УГСН', 'Наименование НП/С или УГСН', 'Наименование образовательных программ',
    'Форма обучения', 'Количество бюджетных мест*', '* Из них количество мест для отдельной квоты',
    '*Из них количество мест для особой квоты', '*Из них количество мест для целевой квоты',
    'Количество мест с полной компенсацией затрат',
)


def ssau_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-251')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 12 or 'на 2026/27 учебный год' not in pdf.pages[0].extract_text():
            raise ValueError('catalog_campaign_mismatch')
        pages = [_friend_b_pdf_rows(page, 9) for page in pdf.pages[:7]]
    if (pages[0][0][0] != 'БАКАЛАВРИАТ/СПЕЦИАЛИТЕТ' or pages[0][1] != SSAU_HEADER
            or pages[-1][0][0] != 'МАГИСТРАТУРА'):
        raise ValueError('catalog_source_structure_changed')
    rows = pages[0][2:] + [row for page in pages[1:-1] for row in page]
    plans = []
    code = None
    for new_code, direction, title, form_label, *places in rows:
        if new_code:
            if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', new_code) or not direction:
                raise ValueError('catalog_source_structure_changed')
            code = new_code
        if not title or code is None:
            raise ValueError('catalog_source_structure_changed')
        if not new_code and not form_label and not any(places):
            plans[-1][1].append(title)
            continue
        if form_label not in SUSU_FORMS:
            raise ValueError('catalog_source_structure_changed')
        plans.append((code, [title], SUSU_FORMS[form_label], places))
    records = []
    for code, titles, study_form, places in plans:
        if code[3:5] != level_code or form != study_form:
            continue
        if any('для иностранных граждан' in title.lower() for title in titles):
            continue
        # A merged cell is one shared place plan for the listed programmes.
        title = ' / '.join(titles)
        if len(title) > 280:
            continue
        budget, separate, special, target, paid = map(_friend_b_number, places)
        if sum(value or 0 for value in (separate, special, target)) > (budget or 0):
            continue
        if not (budget or paid):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, separate=separate,
                             special=special, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['kpfu-places-2026-v1'] = kpfu_places_2026
PDF_EXTRACTORS['ssau-places-2026-v1'] = ssau_places_2026


def _ncsa_slots(value):
    return _friend_b_number(value) if value != '-' else None


def _ncsa_programmes(rows, code_by_title=None):
    records = {}
    code = None
    for new_code, direction, title, *values in rows:
        if new_code.startswith(('ВСЕГО', 'Итого')):
            break
        if new_code:
            if not direction or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', new_code):
                raise ValueError('catalog_source_structure_changed')
            code = new_code
        if not title:
            raise ValueError('catalog_source_structure_changed')
        if not new_code and code_by_title and title in code_by_title:
            code = code_by_title[title]
        if code is None or (code, title) in records:
            raise ValueError('catalog_program_identity_ambiguous')
        records[code, title] = tuple(map(_ncsa_slots, values))
    return records


def ncsa_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-96')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 8 or 'на 2026/2027 учебный год в СКГА' not in pdf.pages[0].extract_text():
            raise ValueError('catalog_campaign_mismatch')
        tables = [_friend_b_pdf_rows(page, width)
                  for page, width in zip(pdf.pages, (6, 8, 8, 7, 6, 10, 10))]
    budget, special, separate, target, general, paid, paid_more = tables
    if (budget[1][3:] != ('Итого:', 'из них по очной форме', 'из них по заочной форме')
            or general[:2] != budget[:2]
            or special[2][4:] != ('КЦП', 'в т.ч. особая квота', 'КЦП', 'в т.ч. особая квота')
            or separate[2][4:] != ('КЦП', 'в т.ч. отдельная квота', 'КЦП', 'в т.ч. отдельная квота')
            or target[0][4:] != ('Всего', 'из них по очной форме', 'из них по заочной форме')
            or paid[0][4::2] != ('из них по очной форме', 'из них по очно-заочной форме', 'из них по заочной форме')):
        raise ValueError('catalog_source_structure_changed')
    budgets = _ncsa_programmes(budget[2:])
    specials = _ncsa_programmes(special[3:])
    separates = _ncsa_programmes(separate[3:])
    generals = _ncsa_programmes(general[2:])
    if not budgets.keys() == specials.keys() == separates.keys() == generals.keys():
        raise ValueError('catalog_source_structure_changed')
    title_counts = Counter(title for _, title in budgets)
    code_by_title = {title: code for code, title in budgets if title_counts[title] == 1}
    contract = _ncsa_programmes(paid[1:] + paid_more, code_by_title)
    form_index = {'full-time': 0, 'part-time': 1, 'extramural': 2}[form]
    target_totals = Counter()
    if form != 'part-time':
        for code, _, _, _, overall, full_time, extramural in target[1:-1]:
            total, full, extra = map(_ncsa_slots, (overall, full_time, extramural))
            if total != (full or 0) + (extra or 0):
                raise ValueError('catalog_source_structure_changed')
            target_totals[code] += (full if form == 'full-time' else extra) or 0
    budget_index = 1 if form == 'full-time' else 2
    scoped_counts = Counter(code for (code, _), values in budgets.items() if values[budget_index])
    records = []
    for key in dict.fromkeys((*budgets, *contract)):
        code, title = key
        if code[3:5] != level_code:
            continue
        paid_count = paid_foreign = budget_count = main = separate_count = special_count = target_count = None
        if key in contract:
            total, *parts = contract[key]
            if total != sum(value or 0 for value in parts[::2]):
                continue
            paid_count, paid_foreign = parts[2 * form_index:2 * form_index + 2]
            if (paid_foreign or 0) > (paid_count or 0):
                continue
        if key in budgets and form != 'part-time':
            total, full, extra = budgets[key]
            if total != (full or 0) + (extra or 0):
                continue
            budget_count = budgets[key][budget_index]
            main = generals[key][budget_index]
            offset = 1 if form == 'full-time' else 3
            if specials[key][offset] != budget_count or separates[key][offset] != budget_count:
                continue
            special_count, separate_count = specials[key][offset + 1], separates[key][offset + 1]
            if budget_count and target_totals[code]:
                if scoped_counts[code] != 1:
                    continue
                target_count = target_totals[code]
            if (budget_count or 0) != sum(value or 0 for value in (main, special_count, separate_count, target_count)):
                continue
        if not (budget_count or paid_count):
            continue
        record = _friend_b_program(code, title, form, budget_count, paid_count,
                                   separate_count, special_count, target_count)
        if paid_foreign is not None:
            record['admission_totals']['paid_foreign'] = paid_foreign
        _attach_place_groups(record, review, code, form, title, general=main,
                             separate=separate_count, special=special_count, target=target_count,
                             paid=paid_count if not paid_foreign else None)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['ncsa-places-2026-v1'] = ncsa_places_2026


TPU_SECTIONS = {
    ('bachelor', 'full-time'): (1, 8, 11, 'Очная форма обучения, квалификация – бакалавр (ТПУ)'),
    ('specialist', 'full-time'): (17, 20, 11, 'Очная форма обучения, квалификация – специалист (ТПУ)'),
    ('bachelor', 'part-time'): (20, 21, 8, 'Очно-заочная форма обучения, квалификация – бакалавр (ТПУ)'),
    ('bachelor', 'extramural'): (22, 24, 8, 'Заочная форма обучения квалификация – бакалавр (ТПУ)'),
    ('specialist', 'extramural'): (24, 25, 8, 'Заочная форма обучения квалификация – специалист (ТПУ)'),
}


def tpu_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-296')
    section = TPU_SECTIONS.get((review['level'], form))
    if section is None:
        raise ValueError('catalog_university_scope_mismatch')
    start, stop, width, heading = section
    with pdfplumber.open(BytesIO(body)) as pdf:
        if (len(pdf.pages) != 34 or 'Томский политехнический университет в 2026/27' not in
                clean(pdf.pages[0].extract_text()) or heading not in clean(pdf.pages[start].extract_text())):
            raise ValueError('catalog_campaign_mismatch')
        tables = [_friend_b_pdf_rows(page, width) for page in pdf.pages[start:stop]]
    header_size = 3 if width == 11 else 2
    for table in tables:
        if (table[0][1] != 'Основная образовательная программа'
                or table[0][4] != 'КЦП за счет бюджетных ассигнований федерального бюджета'
                or 'КЦП на договорной основе' not in table[0]):
            raise ValueError('catalog_source_structure_changed')
    rows = [row for table in tables for row in table[header_size:]]
    if not rows[-1][0].startswith('Итого по ТПУ ('):
        raise ValueError('catalog_university_scope_mismatch')
    groups = []
    for direction, title, _, institution, *values in rows[:-1]:
        if not title or (direction and not institution) or institution == 'ЮТИ':
            raise ValueError('catalog_university_scope_mismatch')
        if direction:
            code, _, name = direction.partition(' ')
            if not name or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) or code[3:5] != level_code:
                raise ValueError('catalog_source_structure_changed')
            groups.append((code, name, []))
        if not groups:
            raise ValueError('catalog_source_structure_changed')
        groups[-1][2].append(tuple(map(_friend_b_number, values)))
    records = []
    for code, name, profiles in groups:
        if width == 11:
            budget, special, separate, target, _, paid, _ = profiles[0]
            budget_index, paid_index = 4, 6
        else:
            budget, _, paid, _ = profiles[0]
            special = separate = target = None
            budget_index, paid_index = 1, 3
        if ((budget or 0) != sum(profile[budget_index] or 0 for profile in profiles)
                or (paid or 0) != sum(profile[paid_index] or 0 for profile in profiles)
                or sum(value or 0 for value in (special, separate, target)) > (budget or 0)):
            continue
        if not (budget or paid):
            continue
        record = _friend_b_program(code, name, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, name, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['tpu-places-2026-v1'] = tpu_places_2026


def _friend_b_paid_record(review, code, title, form, paid, foreign=None):
    if not (paid or foreign) or len(title) > 280:
        return None
    record = _friend_b_program(code, title, form, None, paid, None, None, None)
    if foreign is not None:
        record['admission_totals']['paid_foreign'] = foreign
    _attach_place_groups(record, review, code, form, title, paid=paid, foreign=foreign)
    return record


def kbsu_paid_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-85')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 1:
            raise ValueError('catalog_source_structure_changed')
        page = pdf.pages[0]
        if '2026/2027 учебном году' not in clean(page.extract_text()):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 6)
    if (rows[0][:4] != ('Код НП(С)', 'Наименование направления подготовки (специальности)',
                       'Наименование направленности (профиля) образовательной программы', 'Количество мест')
            or rows[1][3:] != ('ОФО', 'ОЗФО', 'ЗФО') or rows[-1][0] != 'Всего:'):
        raise ValueError('catalog_source_structure_changed')
    index = NOSU_FORMS.index(form)
    records = []
    code = None
    for new_code, direction, title, *places in rows[2:-1]:
        if new_code:
            if not direction or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', new_code):
                raise ValueError('catalog_source_structure_changed')
            code = new_code
        if not code or not title:
            raise ValueError('catalog_source_structure_changed')
        if code[3:5] != level_code:
            continue
        if '*' in places[index]:
            continue
        paid = _friend_b_number(places[index]) if places[index] != '‒' else None
        record = _friend_b_paid_record(review, code, title, form, paid)
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def adyg_paid_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-1')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 5 or '2026/2027учебномгоду' not in re.sub(r'\s+', '', pdf.pages[0].extract_text()):
            raise ValueError('catalog_campaign_mismatch')
        pages = [[table.extract(x_tolerance=1) for table in page.find_tables()] for page in pdf.pages[:3]]
    if tuple(map(len, pages)) != (1, 1, 3):
        raise ValueError('catalog_source_structure_changed')
    bachelor = pages[0][0][2:] + pages[1][0] + pages[2][0]
    specialist = pages[2][1][2:]
    for header in (pages[0][0][0], pages[2][1][0]):
        if (clean(header[1]) != 'Количество платных мест (Граждане РФ)'
                or clean(header[4]) != 'Количество платных мест (Иностранные граждане)'):
            raise ValueError('catalog_source_structure_changed')
    index = NOSU_FORMS.index(form)
    records = []
    code = None
    for raw in bachelor if level_code == '03' else specialist:
        if len(raw) != 7:
            raise ValueError('catalog_source_structure_changed')
        title, *places = [clean(cell or '') for cell in raw]
        if not any(places):
            code = None
            continue
        match = re.match(r'(\d{2}\.0[35]\.\d{2})\s*(.+)', title)
        if match:
            code, title = match.groups()
        elif not (code and re.match(r'\d+\)', title)):
            raise ValueError('catalog_source_structure_changed')
        if code[3:5] != level_code:
            raise ValueError('catalog_source_structure_changed')
        title = re.sub(r'^\d+\)\s*', '', title)
        profiles = re.findall(r'«([^»]+)»', title)
        if profiles:
            title = ' / '.join(profiles)
        else:
            title = title.split('.', 1)[0].strip()
        paid, foreign = (_ncsa_slots(places[i]) for i in (index, index + 3))
        record = _friend_b_paid_record(review, code, title, form, paid, foreign)
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['adyg-places-2026-v1'] = adyg_paid_places_2026
PDF_EXTRACTORS['kbsu-places-2026-v1'] = kbsu_paid_places_2026


KUBSU_BUDGET_HEADERS = (
    ('Институт/факультеты, специальности, направления подготовки', 'Код',
     'Контрольные цифры приема (бюджетные места)', '', ''),
    ('', '', 'очная форма обучения', 'очно-заочная форма обучения', 'заочная форма обучения'),
)


def kubsu_budget_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-109')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 5 or 'в 2026-2027 учебном году' not in clean(pdf.pages[0].extract_text()):
            raise ValueError('catalog_campaign_mismatch')
        pages = [page.extract_tables({'snap_x_tolerance': 6}) for page in pdf.pages]
    programmes = []
    for tables in pages:
        if len(tables) != 1 or any(len(row) != 5 for row in tables[0]):
            raise ValueError('catalog_source_structure_changed')
        rows = [tuple(clean(cell or '') for cell in row) for row in tables[0]]
        if tuple(rows[:2]) != KUBSU_BUDGET_HEADERS:
            raise ValueError('catalog_source_structure_changed')
        for title, code, *places in rows[2:]:
            if not code and not any(places):
                if 'ФИЛИАЛ' in title.upper():
                    raise ValueError('catalog_university_scope_mismatch')
                if title and not title.isupper() and programmes:
                    previous, code, values = programmes[-1]
                    programmes[-1] = (f'{previous} {title}', code, values)
                continue
            if not title or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code):
                raise ValueError('catalog_source_structure_changed')
            programmes.append((title, code, places))
    index = NOSU_FORMS.index(form)
    records = []
    for title, code, places in programmes:
        if code[3:5] != level_code or len(title) > 280 or '*' in places[index]:
            continue
        budget = _friend_b_number(places[index])
        if budget:
            records.append(_friend_b_program(code, title, form, budget, None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['kubsu-places-2026-v1'] = kubsu_budget_places_2026


# The signed scan has several displaced OCR rows. Keep only the individually
# checked single-line directions whose code, title and seat cells align.
TSU_SCAN_CODES = {
    '06.03.02', '35.03.01', '35.03.10', '35.03.06', '36.03.02', '05.03.02',
    '51.03.01', '54.03.01', '54.05.03', '10.05.01', '38.05.01',
    '12.03.02', '19.03.01', '42.03.03', '52.05.04', '41.03.01', '41.03.04',
    '43.03.03', '46.03.03', '27.03.02', '37.05.01', '39.03.01', '39.03.02',
    '47.03.01', '36.05.01',
}
TSU_SCAN_EDGES = (320, 345, 368, 391, 414, 438, 460, 483, 506, 529,
                  552, 575, 598, 621, 645, 668, 691, 714, 737, 760)
TSU_SCAN_FORM_COLUMNS = {
    '03': {'full-time': (0, 1), 'part-time': (3, 4), 'extramural': (5, 6)},
    '05': {'full-time': (13, 14), 'part-time': (15, 16), 'extramural': (17, 18)},
}


def tsu_scan_places_2026(body, review):
    from bisect import bisect_right

    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-294')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 9:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text() or '')
        if ('ТОМСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ' not in header
                or not re.search(r'2026\s*[-–]\s*2027\s+учебный год', header)):
            raise ValueError('catalog_campaign_mismatch')
        observed = {}
        for page in pdf.pages[:8]:
            if abs(page.width - 842) > 2:
                raise ValueError('catalog_source_structure_changed')
            words = page.extract_words(x_tolerance=1)
            for anchor in words:
                code = anchor['text']
                if not 60 < anchor['x0'] < 92 or code not in TSU_SCAN_CODES:
                    continue
                nearby = [word for word in words if abs(word['top'] - anchor['top']) < 3]
                title = ' '.join(word['text'] for word in nearby if 95 <= word['x0'] < 179)
                level = ' '.join(word['text'] for word in nearby if 179 <= word['x0'] < 226)
                if level != {'03': 'Бакалавриат', '05': 'Специалитет'}[code[3:5]] or not title:
                    raise ValueError('catalog_source_structure_changed')
                if code in observed:
                    raise ValueError('catalog_program_identity_ambiguous')
                columns = {}
                for word in nearby:
                    if word['x0'] < TSU_SCAN_EDGES[0] or word['x1'] > TSU_SCAN_EDGES[-1]:
                        continue
                    column = bisect_right(TSU_SCAN_EDGES, (word['x0'] + word['x1']) / 2) - 1
                    if (column in columns or not word['text'].isdecimal()
                            or not TSU_SCAN_EDGES[column] <= word['x0'] <= word['x1'] <= TSU_SCAN_EDGES[column + 1]):
                        raise ValueError('catalog_source_structure_changed')
                    columns[column] = _friend_b_number(word['text'])
                observed[code] = (title, columns)
    if observed.keys() != TSU_SCAN_CODES:
        raise ValueError('catalog_incomplete_document')
    budget_column, paid_column = TSU_SCAN_FORM_COLUMNS[level_code][form]
    records = []
    for code, (title, columns) in observed.items():
        if code[3:5] != level_code:
            continue
        budget, paid = columns.get(budget_column), columns.get(paid_column)
        if not (budget or paid):
            continue
        record = _friend_b_program(code, title, form, budget, paid, None, None, None)
        _attach_place_groups(record, review, code, form, title, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['tsu-places-2026-v1'] = tsu_scan_places_2026


def kant_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-217')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 4:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text())
        if ('Квоты приема по программам БАЗОВОГО ВЫСШЕГО ОБРАЗОВАНИЯ' not in header
                or 'на 2026/2027 учебный год' not in header):
            raise ValueError('catalog_campaign_mismatch')
        tables = [page.extract_tables({'snap_x_tolerance': 8}) for page in pdf.pages]
    if any(len(page) != 1 or any(len(row) != 7 for row in page[0]) for page in tables):
        raise ValueError('catalog_source_structure_changed')
    rows = [tuple(clean(cell or '') for cell in row) for page in tables for row in page[0]]
    if (rows[0][:2] != ('Код', 'Наименование НП')
            or rows[1][2:] != ('Бюджетные места, всего', 'В том числе, общий конкурс*',
                                'В том числе, квота приема на целевое обучение**',
                                'В том числе, особая квота', 'В том числе, отдельная квота')
            or rows[2][2] != 'по очной форме' or rows[3][0] != 'ИТОГО'):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, *places in rows[4:]:
        if not code and not title and not any(places):
            continue
        if code.startswith('в том числе для') or (not code and not title):
            continue
        if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) or not title:
            raise ValueError('catalog_source_structure_changed')
        if code[3:5] != level_code:
            continue
        budget, general, target, special, separate = map(_friend_b_number, places)
        if budget is None or sum(value or 0 for value in (general, target, special, separate)) != budget:
            continue
        title = title.rstrip('*').strip()
        if len(title) > 280 or not budget:
            continue
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             separate=separate, special=special, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['kant-places-2026-v1'] = kant_places_2026


KUZSTU_HEADER = (
    'Код', 'Направление подготовки/специальность',
    'КЦП (очная форма)', 'КЦП (очно-заочная форма)', 'КЦП (заочная форма)',
    'Количество мест по договорам с оплатой стоимости обучения (очная форма)',
    'Количество мест по договорам с оплатой стоимости обучения (очно-заочная форма)',
    'Количество мест по договорам с оплатой стоимости обучения (заочная форма)',
)


def kuzstu_places_2026(doc, review):
    level_code, form = _friend_b_scope(review, 'miccedu-111')
    title = clean(doc.title.get_text()) if doc.title else ''
    if ('Бакалавриат/специалитет (головной вуз)' not in title
            or 'в 2026/27 учебном году (головной вуз)' not in clean(doc.get_text(' ', strip=True))):
        raise ValueError('catalog_campaign_mismatch')
    tables = [list(map(_friend_b_cells, table.find_all('tr'))) for table in doc.find_all('table')]
    if len(tables) != 2 or not tables[0] or tables[0][0] != KUZSTU_HEADER:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[0][1:-1]
    footer = tables[0][-1]
    if any(len(row) != 8 for row in rows) or footer[0] != 'Итого:' or len(footer) != 7:
        raise ValueError('catalog_source_structure_changed')
    totals = [0] * 6
    observed = set()
    index = NOSU_FORMS.index(form)
    records = []
    for raw_code, name, *places in rows:
        code = raw_code.removesuffix('.')
        if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) or not name or code in observed:
            raise ValueError('catalog_source_structure_changed')
        observed.add(code)
        values = tuple(map(_friend_b_number, places))
        totals = [total + (value or 0) for total, value in zip(totals, values, strict=True)]
        budget, paid = values[index], values[index + 3]
        if code[3:5] != level_code or not (budget or paid):
            continue
        record = _friend_b_program(code, name, form, budget, paid, None, None, None)
        _attach_place_groups(record, review, code, form, name, paid=paid)
        records.append(record)
    if totals != list(map(_friend_b_number, footer[1:])):
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['kuzstu-places-2026-v1'] = kuzstu_places_2026


VOGU_PLACES_HEADER = (
    'Код', 'Направление подготовки',
    'Количество мест в рамках контрольных цифр приема за счет бюджетных ассигнований федерального бюджета',
    'Количество мест по договорам об образовании, заключаемым при приеме на обучение за счет средств физических и (или) юридических лиц',
)


def vogu_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-39')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 6:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text() or '')
        if ('Вологодский государственный университет' not in header
                or 'на 2026-2027 учебный год' not in header or '02.00-67/0011' not in header):
            raise ValueError('catalog_campaign_mismatch')
        tables = [_friend_b_pdf_rows(page, 4) for page in pdf.pages[1:]]
    if any(table[:2] != [VOGU_PLACES_HEADER, ('1', '2', '3', '4')] for table in tables):
        raise ValueError('catalog_source_structure_changed')
    records = []
    section = None
    for code, name, budget_text, paid_text in (row for table in tables for row in table[2:]):
        if not (name or budget_text or paid_text):
            heading = re.fullmatch(r'Направление подготовки (бакалавриата|специалитета|магистратуры) Форма обучения: (\S+)', code)
            if not heading or heading[2] not in SUSU_FORMS or section is not None:
                raise ValueError('catalog_source_structure_changed')
            section = ({'бакалавриата': '03', 'специалитета': '05', 'магистратуры': '04'}[heading[1]],
                       SUSU_FORMS[heading[2]])
            section_rows = []
            continue
        if not section:
            raise ValueError('catalog_source_structure_changed')
        budget, paid = map(_friend_b_number, (budget_text, paid_text))
        if not code and name == 'ИТОГО:':
            if (budget, paid) != (sum(row[2] or 0 for row in section_rows),
                                  sum(row[3] or 0 for row in section_rows)):
                raise ValueError('catalog_source_structure_changed')
            if section == (level_code, form):
                for code, name, budget, paid in section_rows:
                    if re.search(r'\d$', name) or not (budget or paid):
                        continue
                    record = _friend_b_program(code, name, form, budget, paid, None, None, None)
                    _attach_place_groups(record, review, code, form, name, paid=paid)
                    records.append(record)
            section = None
            continue
        if not re.fullmatch(r'\d{2}\.0[345]\.\d{2}', code) or code[3:5] != section[0] or not name:
            raise ValueError('catalog_source_structure_changed')
        section_rows.append((code, name, budget, paid))
    if section is not None:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['vogu-places-2026-v1'] = vogu_places_2026


BGU_PLACE_HEADERS = (
    ('Форма обучения', 'Финансирование', 'Программы', 'Количество мест'),
    ('Общий конкурс', 'Особая квота', 'Целевая квота', 'Отдельная квота', 'Всего'),
)


def bgu_places_2026(doc, review):
    level_code, form = _friend_b_scope(review, 'miccedu-12')
    title = clean(doc.title.get_text()) if doc.title else ''
    if title != 'БГУ: Контрольные цифры приема на программы бакалавриата и специалитета в 2026 году':
        raise ValueError('catalog_campaign_mismatch')
    records = []
    observed_codes = set()
    for table in doc.select('#MainContent1 div[id=listprogram] > table'):
        heading = table.find_previous('h3')
        direction = table.find_previous('h4')
        if not heading or clean(heading.get_text()) != 'Основной набор' or not direction:
            raise ValueError('catalog_university_scope_mismatch')
        match = re.fullmatch(r'(?:Направление бакалавриата|Специальность) (\d{2}\.0[35]\.\d{2}) (.+)',
                             clean(direction.get_text(' ', strip=True)))
        if not match or match[1] in observed_codes:
            raise ValueError('catalog_source_structure_changed')
        code, name = match.groups()
        observed_codes.add(code)
        rows = table.find_all('tr')
        if tuple(map(_friend_b_cells, rows[:2])) != BGU_PLACE_HEADERS:
            raise ValueError('catalog_source_structure_changed')
        if code[3:5] != level_code:
            continue
        by_funding = {}
        for row in rows[2:]:
            cells = row.find_all('td')
            if len(cells) != 8:
                raise ValueError('catalog_source_structure_changed')
            # The official HTML nests the other cells inside the unclosed form cell.
            label = clean(' '.join(cells[0].find_all(string=True, recursive=False))).lower()
            funding = clean(cells[1].get_text(' ', strip=True))
            if label not in SUSU_FORMS or not cells[2].get_text(strip=True):
                raise ValueError('catalog_source_structure_changed')
            if SUSU_FORMS[label] != form:
                continue
            if funding == 'из Федерального бюджета':
                kind = 'budget'
            elif funding in ('по договорам', 'по договорам Льготный кредит'):
                kind = 'paid'
            else:
                raise ValueError('catalog_source_structure_changed')
            by_funding.setdefault(kind, []).append(
                tuple(_friend_b_number(clean(cell.get_text())) for cell in cells[3:]))
        if any(len(entries) != 1 or None in entries[0] or sum(entries[0][:4]) != entries[0][4]
               for entries in by_funding.values()):
            continue
        general, special, target, separate, budget = by_funding.get('budget', [(None,) * 5])[0]
        paid = by_funding.get('paid', [(None,) * 5])[0][4]
        if not (budget or paid):
            continue
        record = _friend_b_program(code, name, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, name, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['bgu-places-2026-v1'] = bgu_places_2026


def omgpu_paid_places_2026(body, review):
    import pdfplumber

    level_code, form = _friend_b_scope(review, 'miccedu-182')
    if level_code != '03':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 8:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text() or '')
        if ('магистратуры на 2026/2027 учебный год' not in header
                or 'ПЕДАГОГИЧЕСКИЙ УНИВЕРСИТЕТ» В 2026 ГОДУ' not in header):
            raise ValueError('catalog_campaign_mismatch')
        if 'В ФИЛИАЛ ФГБОУ ВО' not in clean(pdf.pages[6].extract_text() or ''):
            raise ValueError('catalog_university_scope_mismatch')
        tables = [page.extract_tables({'snap_x_tolerance': 6}) for page in pdf.pages[:6]]
    if any(len(page) != 1 or any(len(row) != 7 for row in page[0]) for page in tables):
        raise ValueError('catalog_source_structure_changed')
    rows = [tuple(clean(cell or '') for cell in row) for page in tables for row in page[0]]
    if rows[0][:5] != (
        'Направление подготовки', 'Направленность (профиль)', 'Форма обучения', 'Срок обучени я',
        'Кол-во мест за счет средств физических и (или) юридических лиц',
    ):
        raise ValueError('catalog_source_structure_changed')
    code = None
    records = []
    for direction, title, form_label, _, paid_text, *_ in rows[1:]:
        if not (form_label or paid_text):
            if direction:
                code = None
            continue
        if direction:
            match = re.match(r'(\d{2}\.03\.\d{2})\s+\S', direction)
            if not match:
                raise ValueError('catalog_source_structure_changed')
            code = match[1]
        if '*' in form_label or not title:
            continue
        if not code or form_label not in SUSU_FORMS:
            raise ValueError('catalog_source_structure_changed')
        if SUSU_FORMS[form_label] != form:
            continue
        paid = _friend_b_number(paid_text)
        record = _friend_b_paid_record(review, code, title, form, paid)
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['omgpu-places-2026-v1'] = omgpu_paid_places_2026


def brstu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-23')
    sections = {
        ('03', 'full-time'): ((2, 0), (3, 0)),
        ('03', 'part-time'): ((3, 1),),
        ('03', 'extramural'): ((3, 2),),
        ('05', 'full-time'): ((4, 0),),
        ('05', 'extramural'): ((4, 1),),
    }
    locations = sections.get((level, form))
    if locations is None:
        raise ValueError('catalog_incomplete_document')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 6 or not all(text in header for text in (
            '15.04.2026 Братск № 221', 'БРАТСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ',
            'на 2026/27 учебный год',
        )):
            raise ValueError('catalog_campaign_mismatch')
        for page_index, table_index in locations:
            page = pdf.pages[page_index]
            tables = page.find_tables()
            if len(tables) != (1 if page_index == 2 else 3):
                raise ValueError('catalog_source_structure_changed')
            table = tables[table_index]
            rows = table.extract()
            width = {'full-time': 7, 'part-time': 3, 'extramural': 4}[form]
            if any(len(row) != width for row in rows):
                raise ValueError('catalog_source_structure_changed')
            if form == 'full-time':
                columns = tuple(clean(cell or '') for cell in rows[2][3:6])
                if columns != ('целевая квота', 'особая квота', 'отдельная квота'):
                    raise ValueError('catalog_source_structure_changed')
            elif clean(rows[0][2] or '') != 'Дополнительные платные места':
                raise ValueError('catalog_source_structure_changed')
            for cells, row in zip(table.rows, rows, strict=True):
                code = clean(row[0] or '')
                if not re.match(r'^\d{2}\.', code):
                    continue
                title = clean((row[1] or '').replace('-\n', '-'))
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or not title:
                    raise ValueError('catalog_source_structure_changed')
                if form == 'full-time':
                    target_cell = page.crop(cells.cells[3])
                    # The target quota may carry a superscript referring to the annex notes.
                    target_text = ''.join(c['text'] for c in target_cell.chars if c['size'] >= 11)
                    budget, target, special, separate, paid = map(
                        _ncsa_slots, (row[2], target_text.strip(), *row[4:])
                    )
                    if sum(value or 0 for value in (target, special, separate)) > (budget or 0):
                        continue
                else:
                    budget = target = special = separate = None
                    paid = _ncsa_slots(row[2])
                record = _friend_b_program(code, title, form, budget, paid,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, special=special,
                                     separate=separate, target=target, paid=paid)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['brstu-places-2026-v1'] = brstu_places_2026


def _gorski_plan_rows(page):
    words = page.extract_words()
    indices = [
        word for word in words if 44 < word['x0'] < 59
        and word['text'].isdigit()
        and any(66 < code['x0'] < 72 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', code['text'])
                and abs(code['top'] - word['top']) < 13 for code in words)
    ]
    for index in indices:
        if not 13 <= int(index['text']) <= 34:
            continue
        top = index['top']
        row = [word for word in words if abs(word['top'] - top) < 11]
        title = ' '.join(word['text'] for word in row if 66 < word['x0'] < 252)
        profile = ' '.join(word['text'] for word in row if 252 <= word['x0'] < 373)
        form = ' '.join(word['text'] for word in row if 373 <= word['x0'] < 446)
        counts = [word['text'] for word in row
                  if word['x0'] > 480 and abs(word['top'] - top) < 3]
        code, separator, direction = title.partition(' ')
        if (not separator or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code)
                or form.lower() not in SUSU_FORMS or not profile or len(counts) != 8):
            raise ValueError('catalog_source_structure_changed')
        name = direction if profile == 'Нет профиля' else f'{direction} ({profile})'
        yield int(index['text']), code, name, SUSU_FORMS[form.lower()], counts


def gorski_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1636')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 3 or not all(text in header for text in (
            'Сведения о плане приема на обучение в 2026/2027 учебном году',
            'Горский ГАУ', 'федерального бюджета', 'КЦП',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = [row for page in pdf.pages[:2] for row in _gorski_plan_rows(page)]
    if [row[0] for row in rows] != list(range(13, 35)):
        raise ValueError('catalog_source_structure_changed')
    for _, code, title, row_form, values in rows:
        if code.split('.')[1] != level or row_form != form:
            continue
        total, budget, kcp, separate, special, target, regional, paid = map(int, values)
        if budget != kcp + separate + special + target or total != budget + paid or regional:
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['gorski-places-2026-v1'] = gorski_places_2026


def kirovgma_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1586')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 1 or 'План приема граждан на первый курс в 2026 году' not in clean(
            page.extract_text() or ''
        ):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 7)
    if rows[2][3:] != ('общий конкурс', 'квота лиц с особыми правами',
                        'отдельная кота', 'целевая квота'):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for direction, label, *values in rows[4:]:
        code, title = direction.split(' ', 1)
        if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) or label not in SUSU_FORMS:
            raise ValueError('catalog_source_structure_changed')
        if code.split('.')[1] != level or SUSU_FORMS[label] != form:
            continue
        budget, general, special, separate, target = map(int, values)
        if budget != general + special + separate + target:
            continue
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['kirovgma-places-2026-v1'] = kirovgma_places_2026


def raikin_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-112814')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 1 or 'Количество мест для приема на обучение на 2026/2027 учебный год' not in clean(
            page.extract_text() or ''
        ):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 8)
    if (rows[0][3] != 'Очная форма обучения'
            or rows[2][3:7] != ('отдельная квота', 'особая квота', 'целевая квота', 'бюджетн. места')
            or rows[1][7] != 'С оплатой стоимости обучения'):
        raise ValueError('catalog_source_structure_changed')
    # The 30 places in the parent row are already distributed between the two profiles.
    if rows[7][:3] != ('1.', '52.05.01', 'Актерское искусство') or (
        int(rows[7][7]) != int(rows[8][7]) + int(rows[9][7])
    ):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for _, code, title, *values in rows[5:7] + rows[8:]:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        separate, special, target, budget, paid = map(int, values)
        if budget < separate + special + target:
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, special=special,
                             separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['raikin-places-2026-v1'] = raikin_places_2026


def surgu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-110410')
    full_time = form == 'full-time'
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        expected_form = 'Очная форма обучения' if full_time else 'Очно-заочная, заочная формы обучения'
        if len(pdf.pages) != (3 if full_time else 2) or not all(text in header for text in (
            'на 2026/27 учебный год', expected_form,
        )):
            raise ValueError('catalog_campaign_mismatch')
        for page_index, page in enumerate(pdf.pages):
            rows = _friend_b_pdf_rows(page, 8 if full_time else 4)
            if full_time:
                columns = rows[4 if page_index == 0 else 3][3:7]
                if columns != ('по общему конкурсу', 'по отдельной квоте',
                               'для лиц, имеющих особые права', 'на целевое обучение'):
                    raise ValueError('catalog_source_structure_changed')
            elif rows[1][2:] != ('очно-заочная форма обучения', 'заочная форма обучения'):
                raise ValueError('catalog_source_structure_changed')
            for code, title, *values in rows:
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or code.endswith('.00'):
                    continue
                if full_time:
                    budget, general, separate, special, target, paid = map(_friend_b_number, values)
                    if budget is not None and budget != sum(
                        value or 0 for value in (general, separate, special, target)
                    ):
                        continue
                else:
                    budget = general = separate = special = target = None
                    paid = _friend_b_number(values[0 if form == 'part-time' else 1])
                if not (budget or paid):
                    continue
                record = _friend_b_program(code, title, form, budget, paid,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target, paid=paid)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['surgu-places-2026-v1'] = surgu_places_2026


def sarcons_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1730')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 1:
            raise ValueError('catalog_source_structure_changed')
        rows = _friend_b_pdf_rows(pdf.pages[0], 7)
    if 'в 2026 году.' not in rows[0][0] or rows[4][0] != 'Очная форма обучения:':
        raise ValueError('catalog_campaign_mismatch')
    if rows[2][3:] != ('Места по общему конкурсу', 'Места в пределах отдельной квоты',
                        'Места в пределах особой квоты', 'Места в пределах целевой квоты'):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, *values in rows[5:15]:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        budget, general, separate, special, target = map(int, values)
        if budget != general + separate + special + target:
            continue
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def mordgpi_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-126')
    if (level, form) != ('03', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 2 or 'в 2026/2027 учебном году (очная форма обучения)' not in header:
            raise ValueError('catalog_campaign_mismatch')
        for index, page in enumerate(pdf.pages):
            rows = _friend_b_pdf_rows(page, 13)
            if index == 0 and (rows[2][7], rows[2][10]) != (
                'на места в пределах особой квоты', 'на места в пределах отдельной квоты',
            ):
                raise ValueError('catalog_source_structure_changed')
            for row in rows:
                code, title = row[0], row[2]
                if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
                    continue
                budget, special, separate = map(_ncsa_slots, (row[4], row[7], row[10]))
                if not title or not budget or (special or 0) + (separate or 0) > budget:
                    continue
                record = _friend_b_program(code, title, form, budget, None, separate, special, None)
                _attach_place_groups(record, review, code, form, title,
                                     special=special, separate=separate)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def v_gau_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1677')
    columns = {'full-time': 2, 'extramural': 8, 'part-time': 14}
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 2 or not all(text in header for text in (
            'Верхневолжский государственный агробиотехнологический университет',
            'Количество мест для набора в 2026 году',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 20)
    for expected_form, column in zip(
        ('Очная форма обучения', 'Заочная форма обучения', 'Очно-заочная форма обучения'),
        columns.values(), strict=True,
    ):
        if rows[0][column] != expected_form or rows[3][column + 1:column + 5] != (
            'яинавонсо еищбО', 'оварп еобосО', 'атовк яаньледтО', 'атовк яавелеЦ',
        ):
            raise ValueError('catalog_source_structure_changed')
    column = columns[form]
    for row in rows[4:]:
        code, _, title = row[1].partition(' ')
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        budget, general, special, separate, target, paid = map(
            _ncsa_slots, row[column:column + 6]
        )
        if not (budget or paid) or (budget or 0) != sum(
            value or 0 for value in (general, special, separate, target)
        ):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def uvauga_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1760')
    if form not in ('full-time', 'extramural'):
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    offset = 0 if form == 'full-time' else 1
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 2 or ('в Ульяновский институт гражданской авиации в 2026 году'
                                     not in header):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages:
            rows = _friend_b_pdf_rows(page, 13)
            if rows[1][3:] != ('очное', 'заочное') * 5 or rows[0][3::2] != (
                'Контрольные цифры приема',
                'Места в рамках контрольных цифр приема (основные бюджетные места)',
                'Места в пределах особой квоты', 'Места в пределах отдельной квоты',
                'Места в пределах целевой квоты',
            ):
                raise ValueError('catalog_source_structure_changed')
            code = None
            for heading, title, _, *values in rows[2:]:
                if title.startswith('Итого') or heading == 'Всего':
                    continue
                if heading:
                    code = heading.split(' ', 1)[0]
                    if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code):
                        raise ValueError('catalog_source_structure_changed')
                if code is None or not title:
                    raise ValueError('catalog_source_structure_changed')
                if code.split('.')[1] != level:
                    continue
                budget, general, special, separate, target = map(_ncsa_slots, values[offset::2])
                if not budget or budget != sum(
                    value or 0 for value in (general, special, separate, target)
                ):
                    continue
                record = _friend_b_program(code, title, form, budget, None,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['sarcons-places-2026-v1'] = sarcons_places_2026
PDF_EXTRACTORS['mordgpi-places-2026-v1'] = mordgpi_places_2026
PDF_EXTRACTORS['v-gau-places-2026-v1'] = v_gau_places_2026
PDF_EXTRACTORS['uvauga-places-2026-v1'] = uvauga_places_2026


def kurskmed_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1786')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 2 or not all(text in header for text in (
            'ФГБОУ ВО КГМУ Минздрава России', '(платные места) в 2026 году',
            'только очная форма обучения',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 8)
    if rows[2][3:7] != ('Особая квота', 'Отдельная квота', 'Целевая квота', 'Основные места'):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for title, code, *values in rows:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        budget, special, separate, target, general, paid = map(int, values)
        if budget != special + separate + target + general:
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def siblu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1958')
    if form == 'part-time' or (level == '05' and form != 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 1 or not all(text in header for text in (
            'Сибирский юридический университет', 'приема на 2026/2027 учебный год',
        )):
            raise ValueError('catalog_campaign_mismatch')
        tables = page.extract_tables()
    if len(tables) != 2:
        raise ValueError('catalog_source_structure_changed')
    table = tables[0 if level == '03' else 1]
    width = 11 if level == '03' else 9
    if any(len(row) != width for row in table):
        raise ValueError('catalog_source_structure_changed')
    rows = [tuple(clean(cell or '') for cell in row) for row in table]
    if (rows[0][2] != 'Очная форма обучения'
            or rows[2][3:6] != ('отдельная квота', 'особая квота', 'целевая квота')):
        raise ValueError('catalog_source_structure_changed')
    if form == 'extramural' and (rows[0][6] != 'Заочная форма обучения'
            or rows[2][7:10] != ('целевая квота', 'особая квота', 'отдельная квота')):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, *values in rows[3:]:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            raise ValueError('catalog_source_structure_changed')
        if form == 'full-time':
            budget, separate, special, target = map(_ncsa_slots, values[:4])
        else:
            budget, target, special, separate = map(_ncsa_slots, values[4:8])
        if not budget or budget < sum(value or 0 for value in (target, special, separate)):
            continue
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, special=special,
                             separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def ibispb_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1824')
    columns = {'full-time': 4, 'part-time': 5, 'extramural': 6}
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 1 or not all(text in header for text in (
            'Международный банковский институт имени Анатолия Собчака', '2026-2027 учебном году',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 7)
    if (rows[4][2] != 'ОФО (очная форма обучения)' or rows[4][5:] != (
        'ОЗФО (очно-заочная форма)', 'ЗФО (заочная форма обучения)',
    ) or rows[5][4:] != ('Договор',) * 3):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for index, row in enumerate(rows):
        code, title = row[:2]
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        paid = int(row[columns[form]])
        budget = general = special = separate = target = None
        if form == 'full-time':
            budget_text = re.fullmatch(r'(\d+)(?:, из них:?)?', row[2])
            if not budget_text:
                raise ValueError('catalog_source_structure_changed')
            budget = int(budget_text[1])
            if budget:
                quotas = [re.fullmatch(r'(Целевая|Отдельная|Особая|Общий конкурс)\s*-\s*(\d+)',
                                      item[3]) for item in rows[index:index + 4]]
                if [match[1] if match else '' for match in quotas] != [
                    'Целевая', 'Отдельная', 'Особая', 'Общий конкурс',
                ]:
                    raise ValueError('catalog_source_structure_changed')
                target, separate, special, general = [int(match[2]) for match in quotas]
                if budget != target + separate + special + general:
                    continue
        if not (budget or paid):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['kurskmed-places-2026-v1'] = kurskmed_places_2026
PDF_EXTRACTORS['siblu-places-2026-v1'] = siblu_places_2026
PDF_EXTRACTORS['ibispb-places-2026-v1'] = ibispb_places_2026


def donntu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-666669186')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 2 or 'Донецкий национальный технический университет' not in clean(
            page.extract_text() or ''
        ):
            raise ValueError('catalog_university_scope_mismatch')
        bachelors = _friend_b_pdf_rows(page, 12)
        specialists = _friend_b_pdf_rows(pdf.pages[1], 12)
    if '2026/2027 учебный год' not in bachelors[0][2]:
        raise ValueError('catalog_campaign_mismatch')
    if (bachelors[1][3], bachelors[1][7], bachelors[1][11].replace(' ', '')[::-1]) != (
        'очная ф.о.', 'заочная ф.о.', 'очно-заочнаяф.о.',
    ):
        raise ValueError('catalog_source_structure_changed')
    headings = tuple(value.replace(' ', '')[::-1] for value in bachelors[2][3:11])
    if headings != ('основныеместа', 'отдельнаяквота', 'особаяквота', 'целеваяквота') * 2:
        raise ValueError('catalog_source_structure_changed')
    rows = bachelors[4:] if level == '03' else specialists[1:]
    records = []
    for code, title, total, *values in rows:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        places = tuple(map(_ncsa_slots, values))
        if _ncsa_slots(total) != sum(value or 0 for value in places):
            continue
        if form == 'part-time':
            budget, general, separate, special, target = places[-1], None, None, None, None
        else:
            offset = 0 if form == 'full-time' else 4
            general, separate, special, target = places[offset:offset + 4]
            budget = sum(value or 0 for value in (general, separate, special, target))
        if not budget:
            continue
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def kubsau_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1782')
    expected_level = {'03': 'Бакалавриат', '05': 'Специалитет'}[level]
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 14:
            raise ValueError('catalog_source_structure_changed')
        header = clean(pdf.pages[0].extract_text() or '')
        if ('2026/27 учебный год' not in header
                or 'КУБАНСКИЙ ГОСУДАРСТВЕННЫЙ АГРАРНЫЙ УНИВЕРСИТЕТ' not in header):
            raise ValueError('catalog_campaign_mismatch')
        start, stop, width, heading = {
            'full-time': (0, 9, 13, 'I. Очная форма обучения'),
            'part-time': (9, 10, 6, 'II. Очно-заочная форма обучения'),
            'extramural': (10, 14, 11, 'III. Заочная форма обучения'),
        }[form]
        if heading not in clean(pdf.pages[start].extract_text() or ''):
            raise ValueError('catalog_source_structure_changed')
        rows = []
        for page in pdf.pages[start:stop]:
            table = _friend_b_pdf_rows(page, width)
            if form == 'part-time':
                if not table[0][-1].startswith('Количество мест по договорам'):
                    raise ValueError('catalog_source_structure_changed')
                rows.extend(table[1:])
            else:
                column = 7 if form == 'full-time' else 6
                if table[2][column:column + 2] != ('особая квота', 'отдельная квота'):
                    raise ValueError('catalog_source_structure_changed')
                if form == 'full-time' and table[1][11:] != (
                    'основные места', 'выделенные места для иностранных граждан',
                ):
                    raise ValueError('catalog_source_structure_changed')
                rows.extend(table[3:])
    for index, row in enumerate(rows):
        if not re.fullmatch(r'\d+\.', row[0]):
            continue
        direction, title, level_name, *values = row[2:] if form == 'full-time' else row[1:]
        if level_name != expected_level:
            continue
        match = re.match(rf'^(\d{{2}}\s*\.{level}\s*\.\s*\d{{2}})(?=\s|$)', direction)
        if not match or not title:
            continue
        code = match[1].replace(' ', '')
        if form == 'full-time' and index + 1 < len(rows):
            continuation = rows[index + 1]
            if continuation[:3] == ('', '', '') and continuation[3] and not any(continuation[4:]):
                title = f'{title} {continuation[3]}'
        if form == 'part-time':
            total, paid = map(_ncsa_slots, values)
            budget = special = separate = target = general = foreign = None
        else:
            total, budget, special, separate, target, general, paid, *rest = map(_ncsa_slots, values)
            foreign = rest[0] if rest else None
        if (not total or total != sum(value or 0 for value in (budget, paid, foreign))
                or (budget or 0) != sum(value or 0 for value in (special, separate, target, general))):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        if foreign is not None:
            record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid, foreign=foreign)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['donntu-places-2026-v1'] = donntu_places_2026
PDF_EXTRACTORS['kubsau-places-2026-v1'] = kubsau_places_2026


def rea_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-209')
    sections = {
        'БАКАЛАВРИАТ (очная форма)': ('03', 'full-time'),
        'СПЕЦИАЛИТЕТ (очная форма)': ('05', 'full-time'),
        'БАКАЛАВРИАТ (очно-заочная форма)': ('03', 'part-time'),
        'СПЕЦИАЛИТЕТ (очно-заочная форма)': ('05', 'part-time'),
    }
    if (level, form) not in sections.values():
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    section = None
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 4 or not all(text in header for text in (
            '2026/27 учебный год', 'Плеханова" (г. Москва)',
        )):
            raise ValueError('catalog_campaign_mismatch')
        for index, page in enumerate(pdf.pages):
            rows = _friend_b_pdf_rows(page, 13)
            if index == 0 and (rows[1][5:9] != (
                'основные конкурсные места', 'особая квота', 'отдельная квота', 'целевая квота',
            ) or not rows[2][12].startswith('в том числе для приема иностранных граждан')):
                raise ValueError('catalog_source_structure_changed')
            for position, (label, code, title, _, *values) in enumerate(rows):
                if label in sections:
                    section = sections[label]
                    continue
                # Direction totals and their department breakdown overlap. Use the published totals.
                if section != (level, form) or not code:
                    continue
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or not title:
                    raise ValueError('catalog_source_structure_changed')
                budget, general, special, separate, target = map(int, values[:5])
                paid, foreign = map(int, values[-2:])
                if code == '54.03.01' and form == 'part-time':
                    continuation = rows[position + 1]
                    if (continuation[:3] != ('', '', '') or not continuation[3]
                            or continuation[4:9] != ('0',) * 5):
                        raise ValueError('catalog_source_structure_changed')
                    additional_paid, additional_foreign = map(int, continuation[-2:])
                    paid += additional_paid
                    foreign += additional_foreign
                if budget != general + special + separate + target or foreign > paid:
                    continue
                title = title.removesuffix(', всего')
                record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
                record['admission_totals']['paid_foreign'] = foreign
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target,
                                     paid=paid - foreign, foreign=foreign)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def ranepa_paid_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1783')
    column = {'full-time': 3, 'part-time': 4, 'extramural': 5}[form]
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 4 or 'специалитета на 2026/27 учебный год' not in clean(
            pdf.pages[0].extract_text() or ''
        ):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages:
            rows = _friend_b_pdf_rows(page, 9)
            if (not rows[0][6].startswith('Из них количество платных мест для приема иностранных')
                    or rows[1][3:6] != ('очная форма обучения', 'очно-заочная форма обучения',
                                        'заочная форма обучения')
                    or rows[1][3:6] != rows[1][6:]):
                raise ValueError('catalog_source_structure_changed')
            for row in rows[3:]:
                code = row[0].partition(' ')[0]
                title = row[1]
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
                    continue
                paid, foreign = map(_friend_b_number, (row[column], row[column + 3]))
                if not paid or foreign is None or foreign > paid or not title or len(title) > 280:
                    continue
                record = _friend_b_program(code, title, form, None, paid, None, None, None)
                record['admission_totals']['paid_foreign'] = foreign
                _attach_place_groups(record, review, code, form, title,
                                     paid=paid - foreign, foreign=foreign)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def gumrf_paid_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1707')
    if level == '05' and form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        level_name = 'бакалавриата' if level == '03' else 'специалитета'
        if len(pdf.pages) != (2 if level == '03' else 1) or not all(text in header for text in (
            f'программам {level_name} на 2026/27 учебный год', 'от 27 марта 2026 № 276',
            'Макарова',
        )):
            raise ValueError('catalog_campaign_mismatch')
        if form == 'full-time':
            tables = pdf.pages[0].extract_tables()
            if len(tables) != (1 if level == '03' else 2) or any(
                len(row) != 4 for row in tables[0]
            ):
                raise ValueError('catalog_source_structure_changed')
            table = [tuple(clean(cell or '') for cell in row) for row in tables[0]]
            if 'по очной форме обучения' not in table[0][3]:
                raise ValueError('catalog_source_structure_changed')
            rows = [(code, title, (paid,)) for code, _, title, paid in table[1:-1]]
        elif level == '05':
            tables = pdf.pages[0].extract_tables()
            if len(tables) != 2 or any(len(row) != 7 for row in tables[1]):
                raise ValueError('catalog_source_structure_changed')
            table = [tuple(clean(cell or '') for cell in row) for row in tables[1]]
            if 'по заочной форме обучения' not in table[0][3] or table[1][3:] != (
                'на базе СОО (11 кл.)', 'на базе СПО', 'на базе ВО', 'Всего',
            ):
                raise ValueError('catalog_source_structure_changed')
            rows = [(row[0], row[2], row[3:]) for row in table[2:-1]]
        else:
            table = _friend_b_pdf_rows(pdf.pages[1], 8)
            start, end, title_column, marker = {
                'extramural': (0, 9, 3, 'заочной'),
                'part-time': (10, 13, 2, 'очно- заочной'),
            }[form]
            if (f'по {marker} форме обучения' not in table[start][4]
                    or table[start + 1][4:] != ('на базе СОО (11 кл.)', 'на базе СПО',
                                                 'на базе ВО', 'Всего')):
                raise ValueError('catalog_source_structure_changed')
            rows = [(row[0], row[title_column], row[4:]) for row in table[start + 2:end]]
    records = []
    code = None
    for new_code, title, values in rows:
        if new_code:
            code = new_code
        if not code or not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or not title:
            raise ValueError('catalog_source_structure_changed')
        seats = tuple(map(int, values))
        paid = seats[-1]
        if len(seats) > 1 and sum(seats[:-1]) != paid:
            continue
        record = _friend_b_paid_record(review, code, title, form, paid)
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['rea-places-2026-v1'] = rea_places_2026
PDF_EXTRACTORS['ranepa-places-2026-v1'] = ranepa_paid_places_2026
PDF_EXTRACTORS['gumrf-places-2026-v1'] = gumrf_paid_places_2026


def batip_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1822')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 1 or not all(text in header for text in (
            'В БАЛТИЙСКУЮ АКАДЕМИЮ ТУРИЗМА И ПРЕДПРИНИМАТЕЛЬСТВА',
            '2026/2027 учебного года',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 14)
        if (rows[0][1::5] != ('Очная', 'Очно-заочная', 'Заочная')
                or rows[3][0] != 'отдельная квота' or rows[4][0] != 'особая квота'
                or rows[5][0] != 'целевая квота'
                or rows[7][0] != 'по договорам об образовании (платные места)'):
            raise ValueError('catalog_source_structure_changed')
        columns = {'full-time': range(1, 6), 'part-time': range(6, 11),
                   'extramural': range(11, 14)}
        table = page.find_table()
        records = []
        for column in columns[form]:
            # Read the rotated heading in PDF drawing order, including multi-line labels.
            cell = page.crop(table.rows[1].cells[column])
            if not cell.chars or any(char['matrix'][1] < 0.9 for char in cell.chars):
                raise ValueError('catalog_source_structure_changed')
            heading = clean(''.join(char['text'] for char in cell.chars))
            code, separator, title = heading.partition(' ')
            if not separator or not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
                raise ValueError('catalog_source_structure_changed')
            budget, separate, special, target, general, paid = (
                int(rows[index][column]) for index in range(2, 8)
            )
            if (not (budget or paid) or budget != general + special + separate + target
                    or budget + paid != int(rows[8][column])):
                continue
            record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
            _attach_place_groups(record, review, code, form, title, general=general,
                                 special=special, separate=separate, target=target, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['batip-places-2026-v1'] = batip_places_2026


def nnovcons_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1652')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    # Each title occupies several physical lines in the borderless PDF table.
    spans = (
        ((16, 19, 17), (20, 24, 21), (26, 27, 26), (28, 34, 30),
         (36, 39, 37), (43, 47, 45)),
        ((0, 7, 3), (7, 10, 8), (11, 14, 12), (15, 16, 15), (18, 19, 18)),
    )
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 2 or not all(text in header for text in (
            'в Нижегородскую государственную консерваторию им. М.И. Глинки в 2026 году',
            'по консерватории в целом, по очной форме обучения',
        )):
            raise ValueError('catalog_campaign_mismatch')
        for index, page in enumerate(pdf.pages):
            rows = _friend_b_pdf_rows(page, 9)
            if len(rows) != (48, 20)[index] or (index == 0 and (
                rows[10][4:7] != ('Основные', 'Отдельная', 'Особая') or rows[11][3] != 'Всего КЦП'
            )):
                raise ValueError('catalog_source_structure_changed')
            for start, end, number_row in spans[index]:
                _, code, _, *values = rows[number_row]
                if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code):
                    raise ValueError('catalog_source_structure_changed')
                if code.split('.')[1] != level:
                    continue
                fragments = [row[2] for row in rows[start:end] if row[2]]
                title = re.sub(r'-\s+', '-', ' '.join(fragments))
                budget, general, separate, special, target, paid = map(int, values)
                if not title or budget != general + separate + special + target:
                    continue
                record = _friend_b_program(code, title, form, budget, paid,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target, paid=paid)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def usma_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1607')
    if level != '05':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 1 or not all(text in clean(page.extract_text() or '') for text in (
            'на 2026/27 учебный год', 'Уральский государственный медицинский университет',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 6)
    if rows[1][2:] != ('Всего', 'из них по очной форме', 'из них по очно- заочной форме',
                        'из них по заочной форме'):
        raise ValueError('catalog_source_structure_changed')
    column = {'full-time': 0, 'part-time': 1, 'extramural': 2}[form]
    records = []
    for title, code, total, *by_form in rows[4:]:
        if not re.fullmatch(r'\d{2}\.05\.\d{2}', code):
            continue
        places = tuple(map(int, by_form))
        budget = places[column]
        if not budget or int(total) != sum(places):
            continue
        records.append(_friend_b_program(code, title, form, budget, None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['nnovcons-places-2026-v1'] = nnovcons_places_2026
PDF_EXTRACTORS['usma-places-2026-v1'] = usma_places_2026


def agiki_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1693')
    if form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 2 or not all(text in header for text in (
            '№ 308-ОД', 'платных мест) в ФГБОУ ВО «АГУИККИ» в 2026 году',
        )):
            raise ValueError('catalog_campaign_mismatch')
        first, second = (_friend_b_pdf_rows(page, 6) for page in pdf.pages)
    if first[1][4:] != ('Очная форма', 'Заочная форма'):
        raise ValueError('catalog_source_structure_changed')
    for _, code, _, title, full_time, extramural in first[3:] + second:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        paid = _ncsa_slots(full_time if form == 'full-time' else extramural)
        record = _friend_b_paid_record(review, code, title, form, paid)
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['agiki-places-2026-v1'] = agiki_places_2026


def minin_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-168')
    records = []
    row_form = None
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 3 or 'Мининский университет на 2026-2027 уч.г.' not in header:
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages[:2]:
            rows = _friend_b_pdf_rows(page, 10)
            if rows[1][3:] != ('бюджет', 'из них - общий конкурс', 'из них - отдельная квота',
                                'из них - особая квота', 'из них - детализир ованная целевая квота',
                                'внебюд жет', 'итого'):
                raise ValueError('catalog_source_structure_changed')
            for label, title, raw_code, *values in rows[2:]:
                if label.endswith(' форма обучения'):
                    row_form = SUSU_FORMS.get(label.removesuffix(' форма обучения'))
                    continue
                code = raw_code.removesuffix('.')
                if row_form != form or not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
                    continue
                budget, general, separate, special, target, paid, total = map(_ncsa_slots, values)
                if (not title or '*' in title or not total or total != (budget or 0) + (paid or 0)
                        or (budget or 0) != sum(value or 0 for value in (general, separate, special, target))):
                    continue
                record = _friend_b_program(code, title, form, budget, paid,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target, paid=paid)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def herzen_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-213')
    if form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    column = 3 + (2 if level == '05' else 0) + (1 if form == 'extramural' else 0)
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 11 or not all(text in header for text in (
            'университет им. А. И. Герцена', 'на 2026/27 учебный год',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = [row for page in pdf.pages for row in _friend_b_pdf_rows(page, 9)]
    if (rows[8][3:7] != ('бакалавриата', '', 'специалитета', '')
            or rows[10][3:7] != ('очная', 'заочная', 'очная', 'заочная')):
        raise ValueError('catalog_source_structure_changed')
    for index, row in enumerate(rows):
        code = row[1].partition(' ')[0]
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        title = row[2]
        if index + 1 < len(rows):
            following = rows[index + 1]
            if not following[0] and not any(following[3:]) and following[2]:
                title = clean(f'{title} {following[2]}')
        if not row[column].isdigit() or not int(row[column]) or not title:
            continue
        records.append(_friend_b_program(code, title, form, int(row[column]),
                                         None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def rgisi_paid_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1722')
    if form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 1:
            raise ValueError('catalog_source_structure_changed')
        rows = _friend_b_pdf_rows(pdf.pages[0], 16)
    if 'План приема в РГИСИ' not in rows[0][0] or '2026-2027 учебном году' not in rows[0][0]:
        raise ValueError('catalog_campaign_mismatch')
    if (rows[3][12] != 'Очная форма обучения' or rows[4][12] != 'общий конкурс'
            or rows[3][15] != 'Заочная форма обучения: общий конкурс'
            or not rows[4][14].startswith('в т.ч. конкурс для граждан иностранных')):
        raise ValueError('catalog_source_structure_changed')
    records = []
    code = title = None
    for direction, profile, supervisor, *places in rows[7:28]:
        if direction.startswith('П Р О Г Р А М М Ы'):
            continue
        if direction:
            code = direction.partition(' ')[0]
        if profile:
            title = profile
        if not code or not title or code.split('.')[1] != level:
            continue
        if form == 'full-time':
            paid, foreign = map(_ncsa_slots, (places[9], places[11]))
        else:
            paid, foreign = _ncsa_slots(places[12]), None
        if not paid or (foreign or 0) > paid:
            continue
        name = f'{title} ({supervisor})' if supervisor not in ('', '-') else title
        record = _friend_b_program(code, name, form, None, paid, None, None, None)
        if foreign is not None:
            record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, name,
                             paid=paid - (foreign or 0), foreign=foreign)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def yati_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1657')
    if form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 2 or 'Набор 2026-2027 учебного года' not in header:
            raise ValueError('catalog_campaign_mismatch')
        tables = [t for t in pdf.pages[0].extract_tables() if len(t[0]) in (12, 22)]
        continuation = _friend_b_pdf_rows(pdf.pages[1], 10)
    if [len(t) for t in tables] != [7, 6] or len(continuation) != 3:
        raise ValueError('catalog_source_structure_changed')
    bachelor, specialist = tables
    if tuple(clean(value or '') for value in bachelor[1][4:9]) != (
        'КЦП', 'Основные места', 'Целевая квота', 'Особая квота', 'Отдельная квота',
    ) or tuple(specialist[1][i] for i in (8, 10, 12, 14, 17)) != (
        'КЦП', 'Основные', 'Целевая квота', 'Особая', 'Отдельная',
    ):
        raise ValueError('catalog_source_structure_changed')
    rows = [tuple(clean(cell or '') for cell in row[:10]) for row in bachelor[5:]]
    for raw in specialist[4:]:
        row = tuple(clean(raw[i] or '') for i in (0, 1, 2, 5, 8, 9, 12, 13, 16, 19))
        if row[0] == '2':
            row = (row[0], clean(f'{row[1]} {continuation[0][1]}'),
                   clean(f'{row[2]} {continuation[0][2]}'), *row[3:])
        rows.append(row)
    rows.extend(continuation[1:])
    records = []
    for _, title, direction, label, budget, general, target, special, separate, paid in rows:
        code = direction.partition(' ')[0]
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or SUSU_FORMS.get(label) != form:
            continue
        budget, general, special, separate, paid = map(int, (budget, general, special, separate, paid))
        if target.isdigit():
            target = int(target)
        else:
            parts = re.findall(r'(?:^|\s)(\d+) - ', target)
            if not parts:
                continue
            target = sum(map(int, parts))
        if budget != general + target + special + separate:
            continue
        title = re.sub(r'-\s+', '-', title)
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['minin-places-2026-v1'] = minin_places_2026
PDF_EXTRACTORS['herzen-places-2026-v1'] = herzen_places_2026
PDF_EXTRACTORS['rgisi-places-2026-v1'] = rgisi_paid_places_2026
PDF_EXTRACTORS['yati-places-2026-v1'] = yati_places_2026


def vsiep_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1991')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 1 or not all(text in clean(page.extract_text() or '') for text in (
            'Восточно-Сибирский институт экономики и права',
            'платных образовательных услуг на 2026-2027 уч. году',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 8)
    if rows[1][4:] != ('О/О', 'О-З/О', 'З/О', 'Итого'):
        raise ValueError('catalog_source_structure_changed')
    column = {'full-time': 0, 'part-time': 1, 'extramural': 2}[form]
    records = []
    for _, code, _, title, *values in rows:
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            continue
        *places, total = map(int, values)
        if sum(places) != total:
            continue
        record = _friend_b_paid_record(review, code, title, form, places[column])
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def spbiem_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-2063')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if (len(pdf.pages) != 1 or not str(pdf.metadata.get('CreationDate', '')).startswith('D:20260415')
                or 'По договорам об образовании за счет средств' not in header):
            raise ValueError('catalog_campaign_mismatch')
        tables = page.extract_tables()
    if [len(table) for table in tables] != [20, 20] or any(
        len(row) != 5 for table in tables for row in table
    ):
        raise ValueError('catalog_source_structure_changed')
    budget_rows, paid_rows = [
        [tuple(clean(cell or '') for cell in row) for row in table] for table in tables
    ]
    if any(table[0] != ('Направление', 'Очная', 'Очно-заочная', 'Заочная', 'Итого')
           for table in (budget_rows, paid_rows)):
        raise ValueError('catalog_source_structure_changed')
    column = {'full-time': 0, 'part-time': 1, 'extramural': 2}[form]
    records = []
    for (direction, *budgets), (paid_direction, *payments) in zip(budget_rows, paid_rows, strict=True):
        code, _, title = direction.partition(' ')
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            continue
        if paid_direction != direction:
            raise ValueError('catalog_source_structure_changed')
        paid = tuple(map(_ncsa_slots, payments))
        if sum(value or 0 for value in paid[:3]) != paid[-1] or not paid[column]:
            continue
        record = _friend_b_program(code, title, form, int(budgets[column]), paid[column],
                                   None, None, None)
        _attach_place_groups(record, review, code, form, title, paid=paid[column])
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def dgi_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1887')
    if level != '03' or form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        header = clean(page.extract_text() or '')
        if len(pdf.pages) != 2 or not all(text in header for text in (
            'ДАГЕСТАНСКИЙ ГУМАНИТАРНЫЙ ИНСТИТУТ', 'программам бакалавриата на 2026 год',
        )):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(page, 14)
    start = 2 if form == 'full-time' else 8
    if (rows[0][start] != ('Очная форма обучения' if start == 2 else 'Заочная форма обучения')
            or rows[3][start + 1:start + 5] != (
                'Квота приема лиц, имеющих особые права', 'Квота целевого приема',
                'Количество мест по общему конкурсу', 'Количество мест по общему конкурсу',
            )):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows[4:]:
        code, _, title = row[0].partition(' ')
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            continue
        total, special, target, general, paid = map(_ncsa_slots, row[start:start + 5])
        if not total or paid is None or total != sum(
            value or 0 for value in (special, target, general, paid)
        ):
            continue
        title = title.removesuffix(' (бакалавриат)')
        budget = total - paid
        record = _friend_b_program(code, title, form, budget, paid, None, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def vgii_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-1653')
    if hashlib.sha256(body).hexdigest() != '21ce06d084e0b387014265980d7bbee5aa0410a04ace29f79f2731fd3a719e87':
        raise ValueError('catalog_source_structure_changed')
    # Verified against both raster pages of Ministry of Culture order No. 2501.
    rows = (
        ('53.03.02', 'Музыкально-инструментальное искусство', 11, 0),
        ('53.03.03', 'Вокальное искусство', 4, 0),
        ('53.03.06', 'Музыкознание и музыкально-прикладное искусство', 5, 3),
        ('52.05.01', 'Актерское искусство', 5, 0),
        ('53.05.01', 'Искусство концертного исполнительства', 18, 0),
        ('53.05.02', 'Художественное руководство оперно-симфоническим оркестром и академическим хором', 8, 0),
        ('53.05.05', 'Музыковедение', 3, 0),
    )
    records = []
    for code, title, full_time, extramural in rows:
        places = {'full-time': full_time, 'extramural': extramural}.get(form)
        if code.split('.')[1] == level and places:
            records.append(_friend_b_program(code, title, form, places, None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['vsiep-places-2026-v1'] = vsiep_places_2026
PDF_EXTRACTORS['spbiem-places-2026-v1'] = spbiem_places_2026
PDF_EXTRACTORS['dgi-places-2026-v1'] = dgi_places_2026
PDF_EXTRACTORS['vgii-places-2026-v1'] = vgii_places_2026


def asau_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-1682')
    if hashlib.sha256(body).hexdigest() != '8de1ec0316c1d914311c57522ce6ca246ca84271e4deb7f94a445bceae684798':
        raise ValueError('catalog_source_structure_changed')
    # The scan allocates places by direction, including directions with several profiles.
    # Only the published KCP and its quota columns are used.
    rows = (
        ('19.03.03', 'Продукты питания животного происхождения', (16, 2, 2, 2), None),
        ('21.03.02', 'Землеустройство и кадастры', (33, 4, 4, 1), None),
        ('35.03.01', 'Лесное дело', (20, 2, 2, 1), (15, 2, 2, None)),
        ('35.03.03', 'Агрохимия и агропочвоведение', (20, 2, 2, 5), None),
        ('35.03.04', 'Агрономия', (70, 7, 7, 37), (35, 4, 4, 7)),
        ('35.03.06', 'Агроинженерия', (120, 12, 12, 30), (60, 6, 6, 4)),
        ('35.03.07', 'Технология производства и переработки сельскохозяйственной продукции',
         (40, 4, 4, 13), (25, 3, 3, 1)),
        ('35.03.11', 'Гидромелиорация', (30, 3, 3, None), None),
        ('36.03.01', 'Ветеринарно-санитарная экспертиза', None, (19, 2, 2, 2)),
        ('36.03.02', 'Зоотехния', (30, 3, 3, 22), (25, 3, 3, 1)),
        ('36.05.01', 'Ветеринария', (85, 9, 9, 67), (15, 2, 2, 4)),
    )
    records = []
    for code, title, full_time, extramural in rows:
        values = {'full-time': full_time, 'extramural': extramural}.get(form)
        if code.split('.')[1] != level or values is None:
            continue
        budget, special, separate, target = values
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def lgpu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-666669193')
    expected_form = {'full-time': 'ОФО', 'part-time': 'О-ЗФО', 'extramural': 'ЗФО'}[form]
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != 12 or not all(text in header for text in (
            'ЛУГАНСКИЙ ГОСУДАРСТВЕННЫЙ ПЕДАГОГИЧЕСКИЙ УНИВЕРСИТЕТ',
            'на 2026/27 учебный год с учётом установленных квот',
        )):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages[:11]:
            tables = page.extract_tables()
            if not tables or len(tables[0][0]) < 10:
                raise ValueError('catalog_source_structure_changed')
            for raw in tables[0]:
                row = [clean(cell or '') for cell in raw]
                if any('Старобельский факультет' in cell for cell in row):
                    if not records:
                        raise ValueError('catalog_incomplete_document')
                    return records
                code = row[0]
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
                    continue
                try:
                    column = row.index(expected_form, 3, 6)
                except ValueError:
                    continue
                # Merged cells vary across pages. Use only a separated total followed
                # immediately by its published general-competition part.
                budget, general = row[column + 1:column + 3]
                if not budget.isdecimal() or not general.isdecimal() or not 0 <= int(general) <= int(budget):
                    continue
                title = row[column - 1] or row[column - 2]
                if not title or not int(budget):
                    continue
                records.append(_friend_b_program(code, title, form, int(budget),
                                                 None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['asau-places-2026-v1'] = asau_places_2026
PDF_EXTRACTORS['lgpu-places-2026-v1'] = lgpu_places_2026


def vgsa_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1660')
    with pdfplumber.open(BytesIO(body)) as pdf:
        page = pdf.pages[0]
        if len(pdf.pages) != 3 or not all(text in clean(page.extract_text() or '') for text in (
            'Великолукская ГСХА', '2026', 'КОНТРОЛЬНЫЕ ЦИФРЫ ПРИЕМА',
        )):
            raise ValueError('catalog_campaign_mismatch')
        tables = page.extract_tables()
    if [len(table[0]) for table in tables] != [1, 10]:
        raise ValueError('catalog_source_structure_changed')
    rows = [tuple(clean(c or '') for c in row) for row in tables[1]]
    if rows[6][4:7] != ('целевой', 'особой', 'отдельной') or rows[3][8] != 'Всего мест в рамках КЦП':
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, label, _, *values in rows[9:]:
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code) or SUSU_FORMS.get(label) != form:
            continue
        target, special, separate, general, budget, paid = map(_ncsa_slots, values)
        if not title or (budget or 0) != sum(value or 0 for value in (target, special, separate, general)):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def molochnoe_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1672')
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 3 or 'на 2026/2027 учебный год в ФГБОУ ВО Вологодская ГМХА' not in clean(
            pdf.pages[1].extract_text() or ''
        ):
            raise ValueError('catalog_campaign_mismatch')
        rows = _friend_b_pdf_rows(pdf.pages[1], 15)
    if rows[1][6::3] != ('Очная форма обучения', 'Очно-заочная форма обучения',
                          'Заочная форма обучения'):
        raise ValueError('catalog_source_structure_changed')
    column = {'full-time': 6, 'part-time': 9, 'extramural': 12}[form]
    records = []
    for row in rows[2:]:
        code, title = row[0], row[3]
        if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
            continue
        budget = _ncsa_slots(row[column])
        if title and budget:
            records.append(_friend_b_program(code, title, form, budget, None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def ggtu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-110454')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    page_index, table_index, marker = {
        'full-time': (0, 0, 'очная'), 'part-time': (0, 1, 'очно-заочная'),
        'extramural': (1, 0, 'заочная'),
    }[form]
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        page = pdf.pages[page_index]
        if len(pdf.pages) != 3 or 'образовательных услуг в 2026/2027 учебном году' not in header:
            raise ValueError('catalog_campaign_mismatch')
        if f'Бакалавриат, {marker} форма обучения' not in clean(page.extract_text() or ''):
            raise ValueError('catalog_source_structure_changed')
        tables = page.extract_tables()
        rows = [tuple(clean(c or '') for c in row) for row in tables[table_index]]
    if any(len(row) != 3 for row in rows):
        raise ValueError('catalog_source_structure_changed')
    records = []
    code = None
    for index, (direction, title, paid) in enumerate(rows):
        if re.match(r'^\d{2}\.\d{2}\.\d{2}\b', direction):
            code = direction.partition(' ')[0]
        if not code or not title or not paid.isdecimal() or not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            continue
        if index + 1 < len(rows):
            next_direction, suffix, next_paid = rows[index + 1]
            if suffix and not next_paid and not re.match(r'^\d{2}\.', next_direction):
                title = clean(f'{title} {suffix}')
        record = _friend_b_paid_record(review, code, title, form, int(paid))
        if record:
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def agatu_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-1742')
    if hashlib.sha256(body).hexdigest() != '11b61769416fbe77c1d5d1c7ac411ef4c1f2c5b5174585ecc8f792878565c98a':
        raise ValueError('catalog_source_structure_changed')
    # Verified against the signed KCP scan. The two Oktemsky branch rows are excluded.
    rows = (
        ('06.03.01', 'Охотоведение', 15, 0),
        ('19.03.04', 'Технология продукции и организация общественного питания', 0, 15),
        ('21.03.02', 'Управление земельными ресурсами и недвижимостью', 0, 23),
        ('35.03.01', 'Охрана лесов от пожаров', 21, 22),
        ('35.03.02', 'Лесоинженерное дело', 15, 0),
        ('35.03.04', 'Агробизнес', 18, 0),
        ('35.03.06', 'Электрооборудование и электротехнологии', 28, 22),
        ('35.03.06', 'Технический сервис в агропромышленном комплексе', 27, 21),
        ('35.03.07', 'Технология производства и переработки продукции животноводства', 20, 15),
        ('35.03.10', 'Садово-парковое и ландшафтное строительство', 21, 0),
        ('36.03.02', 'Экономика, управление и организация зооинжиниринга', 35, 15),
        ('36.03.01', 'Ветеринарно-санитарная экспертиза', 15, 15),
        ('36.05.01', 'Ветеринарный врач', 40, 0),
    )
    records = []
    for code, title, full_time, extramural in rows:
        budget = {'full-time': full_time, 'extramural': extramural}.get(form)
        if budget and code.split('.')[1] == level:
            records.append(_friend_b_program(code, title, form, budget, None, None, None, None))
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def almet_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-110154')
    if (level, form) != ('03', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    if hashlib.sha256(body).hexdigest() != '7265ae7cf36b8dfe84d1d96ae3a27ed8c008eeea880013565551e6024a15882a':
        raise ValueError('catalog_source_structure_changed')
    # Verified against the signed federal-budget table for 2026/27.
    rows = (
        ('09.03.04', 'Разработка программно-информационных систем', 30),
        ('13.03.02', 'Электропривод и автоматика промышленных установок и технологических комплексов', 17),
        ('15.03.06', 'Инжиниринг высокотехнологичных производств', 25),
        ('20.03.01', 'Комплексная безопасность промышленных объектов', 15),
        ('21.03.01', 'Геолого-геофизические методы исследования недр', 20),
        ('21.03.01', 'Интегрированное управление разработкой нефтегазовых месторождений', 25),
        ('38.03.05', 'Бизнес-аналитика в экономике', 40),
    )
    return [_friend_b_program(code, title, form, budget, None, None, None, None)
            for code, title, budget in rows]


PDF_EXTRACTORS['vgsa-places-2026-v1'] = vgsa_places_2026
PDF_EXTRACTORS['molochnoe-places-2026-v1'] = molochnoe_places_2026
PDF_EXTRACTORS['ggtu-places-2026-v1'] = ggtu_places_2026
PDF_EXTRACTORS['agatu-places-2026-v1'] = agatu_places_2026
PDF_EXTRACTORS['almet-places-2026-v1'] = almet_places_2026


def vgifk_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-1762')
    if level != '03' or form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    if hashlib.sha256(body).hexdigest() != 'a4f08f35f1b9b22c820f609b0b3131d8cbaac4498148065939b0fe8cb04c686c':
        raise ValueError('catalog_source_structure_changed')
    # The signed cover page is a scan. The remaining direction totals are in the text layer.
    rows = [
        ('38.03.02', 'Менеджмент', (None, None, None, None, None, 10), (None,) * 6),
        ('44.03.02', 'Психолого-педагогическое образование', (12, 10, 1, None, 1, 5),
         (10, 8, 1, None, 1, 10)),
    ]
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 3:
            raise ValueError('catalog_source_structure_changed')
        table = _friend_b_pdf_rows(pdf.pages[1], 13)
    if table[0][11:] != ('ОФО', 'ЗФО') or table[0][1:6] != table[0][6:11]:
        raise ValueError('catalog_source_structure_changed')
    for direction, *values in table[1:]:
        code, _, title = direction.partition(' ')
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code):
            continue
        numbers = tuple(_friend_b_number(value) if value != 'нет' else None for value in values)
        rows.append((code, title, (*numbers[:5], numbers[10]), (*numbers[5:10], numbers[11])))
    records = []
    for code, title, full_time, extramural in rows:
        budget, general, special, target, separate, paid = (
            full_time if form == 'full-time' else extramural
        )
        if not (budget or paid) or (budget or 0) != sum(
            value or 0 for value in (general, special, target, separate)
        ):
            continue
        record = _friend_b_program(code, title, form, budget, paid,
                                   separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['vgifk-places-2026-v1'] = vgifk_places_2026


def gatchina_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-110180')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(text) == 'Количество мест для приема в 2026 году'
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    header = ('Код направления', 'Направление', 'Образовательная программа',
              'КЦП (бюджет)', 'Особая квота', 'Отдельная квота', 'Целевая квота', 'Внебюджет')
    tables = [t.find_all('tr') for t in doc.find_all('table')]
    matching = [rows for rows in tables if rows and _friend_b_cells(rows[0]) == header]
    if len(matching) != 1:
        raise ValueError('catalog_source_structure_changed')
    records = []
    current_form = None
    for row in matching[0][1:]:
        cells = _friend_b_cells(row)
        if len(cells) == 1 and cells[0].lower().endswith(' форма обучения'):
            current_form = SUSU_FORMS.get(cells[0].lower().removesuffix(' форма обучения'))
            continue
        if len(cells) != 8 or current_form is None:
            raise ValueError('catalog_source_structure_changed')
        code, direction, title, *values = cells
        if not re.fullmatch(r'\d{2}\.03\.\d{2}', code) or not (direction and title):
            raise ValueError('catalog_source_structure_changed')
        if current_form != form:
            continue
        budget, special, separate, target, paid = map(_ncsa_slots, values)
        if (not (budget or paid)
                or (budget or 0) < sum(value or 0 for value in (special, separate, target))):
            continue
        record = _friend_b_program(code, title, form, budget, paid,
                                   separate, special, target)
        _attach_place_groups(record, review, code, form, title,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['gatchina-places-2026-v1'] = gatchina_places_2026


# The signed VolSU plans are raster PDFs. Only rows with their own code and
# unmerged seat columns are included. Each transcription is bound to the scan.
VOLSU_SCAN_ROWS = {
    '67a2ffcf5499de627dda0b1a8dfa8c95b38d3ee4283cf0028b633a00a676601e': {
        'full-time': (
            ('01.03.02', 'Математические основы и технологии искусственного интеллекта', 90, 9, 1, 9, 10, 8, 2),
            ('05.03.01', 'Гидрогеология и инженерная геология', 30, 3, 0, 3, 4, 2, 2),
            ('05.03.03', 'Геоинформатика', 30, 3, 0, 3, 4, 2, 2),
            ('05.03.06', 'Экология и охрана окружающей среды', 30, 3, 2, 3, 4, 2, 2),
            ('06.03.01', 'Биоразнообразие и управление биотическими сообществами', 50, 5, 0, 5, 10, 7, 3),
            ('09.03.01', 'Цифровые технологии и моделирование', 29, 3, 0, 3, 5, 3, 2),
            ('09.03.04', 'Разработка программного обеспечения', 142, 15, 0, 15, 10, 8, 2),
            ('09.03.03', 'Интеллектуальный анализ данных', 29, 3, 0, 3, 5, 3, 2),
            ('10.03.01', 'Безопасность компьютерных систем (в сфере связи, информационных и коммуникационных технологий)',
             50, 5, 0, 5, 14, 14, 0),
            ('27.03.02', 'Стандартизация, метрология и цифровое управление системами и технологиями', 28, 3, 0, 3, 6, 6, 0),
            ('28.03.01', 'Наноматериалы в технике и технологиях', 90, 10, 0, 10, 6, 4, 2),
            ('37.03.01', 'Практическая психология управления и психологическое консультирование', 5, 1, 0, 1, 3, 3, 0),
            ('38.03.01', 'Экономика и цифровая трансформация бизнеса', 4, 1, 0, 1, 16, 16, 0),
            ('39.03.02', 'Цифровые технологии в социальной сфере', 18, 2, 0, 2, 16, 14, 2),
            ('40.03.01', 'Общий профиль', 7, 1, 5, 1, 77, 73, 4),
            ('41.03.04', 'Современная российская политика', 19, 2, 0, 2, 15, 14, 1),
            ('41.03.05', 'Мировые политические процессы', 22, 3, 0, 3, 8, 6, 2),
            ('42.03.01', 'PR-менеджмент в бизнесе и политике', 0, 0, 0, 0, 25, 25, 0),
            ('42.03.02', 'Медиакоммуникации в цифровом пространстве', 6, 1, 0, 1, 11, 11, 0),
            ('43.03.02', 'Организация туристской и экскурсионной деятельности', 17, 2, 0, 2, 17, 13, 4),
            ('43.03.03', 'Управление гостиничным бизнесом', 16, 2, 0, 2, 18, 14, 4),
            ('44.03.02', 'Психолого-педагогическое сопровождение работы с различными группами населения', 25, 3, 0, 3, 9, 6, 3),
            ('44.03.05', 'Социальная педагогика. Организация проектной деятельности в образовании', 25, 3, 0, 3, 9, 6, 3),
            ('44.03.05', 'Английский язык. Немецкий язык', 26, 3, 1, 3, 25, 8, 17),
            ('44.03.05', 'Английский язык. Испанский язык', 34, 4, 0, 4, 17, 3, 14),
            ('44.03.05', 'Русский язык. Литература', 40, 4, 0, 4, 50, 16, 34),
            ('45.03.01', 'Отечественная филология', 8, 1, 0, 1, 5, 5, 0),
            ('45.03.02', 'Языки международной коммуникации: английский и китайский языки', 4, 1, 0, 1, 13, 13, 0),
            ('45.03.02', 'Перевод и иностранные языки', 4, 1, 0, 1, 19, 19, 0),
            ('45.03.03', 'Лингвистика и информационные технологии', 5, 1, 0, 1, 9, 9, 0),
            ('46.03.01', 'Исторические исследования и археология', 21, 3, 0, 3, 13, 5, 8),
        ),
        'part-time': (
            ('05.03.06', 'Экология и охрана окружающей среды', 5, 1, 0, 1, 29, 29, 0),
            ('10.03.01', 'Безопасность компьютерных систем (в сфере связи, информационных и коммуникационных технологий)',
             21, 3, 0, 3, 13, 13, 0),
            ('44.03.02', 'Психолого-педагогическое сопровождение работы с различными группами населения',
             10, 1, 0, 1, 24, 24, 0),
        ),
        'extramural': (
            ('05.03.01', 'Гидрогеология и инженерная геология', 6, 1, 0, 1, 28, 28, 0),
            ('39.03.02', 'Социальная защита в государственном и негосударственном секторах', 28, 3, 0, 3, 6, 6, 0),
            ('42.03.01', 'PR-менеджмент в бизнесе и политике', 0, 0, 0, 0, 29, 29, 0),
            ('44.03.01', 'Организация профильного обучения: психолого-педагогические классы', 25, 3, 0, 3, 9, 9, 0),
            ('44.03.05', 'Профессиональное образование. Организация работы с молодежью', 25, 3, 0, 3, 9, 9, 0),
        ),
    },
    'a3f8ecc4ff56f781c4882fabf788156785ab0a1976296a026f122eb0f6ccc65e': {
        'full-time': (
            ('06.05.01', 'Биоинженерия и биоинформатика', 29, 3, 0, 3, 5, 3, 2),
            ('11.05.01', 'Радиоэлектронные системы передачи информации', 90, 10, 0, 10, 6, 6, 0),
            ('38.05.01', 'Финансово-учетное обеспечение экономической безопасности государства и организаций',
             11, 2, 0, 2, 10, 10, 0),
            ('40.05.03', 'Экспертизы веществ, материалов и изделий', 11, 2, 0, 2, 8, 8, 0),
            ('40.05.04', 'Прокурорская деятельность', 3, 1, 0, 1, 47, 47, 0),
        ),
        'extramural': (
            ('38.05.01', 'Финансово-учетное обеспечение экономической безопасности государства и организаций',
             0, 0, 0, 0, 33, 33, 0),
            ('40.05.04', 'Прокурорская деятельность', 0, 0, 0, 0, 65, 65, 0),
        ),
    },
}


def volsu_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-36')
    document = VOLSU_SCAN_ROWS.get(hashlib.sha256(body).hexdigest())
    if document is None:
        raise ValueError('catalog_source_structure_changed')
    records = []
    for code, title, budget, special, target, separate, paid, domestic, foreign in document.get(form, ()):
        if code.split('.')[1] != level:
            continue
        if special + target + separate > budget or domestic + foreign != paid:
            raise ValueError('catalog_invalid_places')
        record = _friend_b_program(code, title, form, budget, paid,
                                   separate, special, target)
        record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, title, special=special,
                             separate=separate, target=target, paid=domestic, foreign=foreign)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['volsu-places-2026-v1'] = volsu_places_2026


def altstu_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-3')
    if not any(clean(text) == 'Информация о приёмной кампании 2026 года'
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    direction = {'03': 'Направление подготовки', '05': 'Специальность'}[level]
    header = ('Форма обучения', 'Код', direction)
    budget_header = (*header, 'Всего', 'Места в рамках контрольных цифр приема (по общему конкурсу)',
                     'Места в пределах особой квоты', 'Места в пределах целевой квоты',
                     'Места в пределах отдельной квоты')
    paid_header = (*header, 'Места по договорам об образовании')
    published = {}
    for table in doc.select('#common_content table'):
        rows = list(map(_friend_b_cells, table.find_all('tr')))
        if not rows or rows[0] not in (budget_header, paid_header):
            continue
        if rows[0] in published:
            raise ValueError('catalog_source_structure_changed')
        places = {}
        for label, code, name, *values in rows[1:]:
            if (not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code)
                    or label not in SUSU_FORMS or len(values) != len(rows[0]) - 3):
                raise ValueError('catalog_source_structure_changed')
            if SUSU_FORMS[label] != form:
                continue
            title = re.sub(r'\(\s+|\s+\)', lambda m: m[0].strip(), name)
            key = (code, title)
            if key in places:
                raise ValueError('catalog_program_identity_ambiguous')
            places[key] = tuple(map(_ncsa_slots, values))
        published[rows[0]] = places
    if set(published) != {budget_header, paid_header}:
        raise ValueError('catalog_source_structure_changed')
    budgets, payments = published[budget_header], published[paid_header]
    records = []
    for code, title in budgets.keys() | payments.keys():
        key = (code, title)
        budget, general, special, target, separate = budgets.get(key, (None,) * 5)
        paid, = payments.get(key, (None,))
        if (not (budget or paid)
                or (budget or 0) != sum(x or 0 for x in (general, special, target, separate))):
            continue
        record = _friend_b_program(code, title, form, budget, paid,
                                   separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return sorted(records, key=lambda record: record['source_key'])


def bstu_shukhov_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-16')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(text) == 'Информация о приеме 2026 г.' for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    tables = [list(map(_friend_b_cells, table.find_all('tr'))) for table in doc.find_all('table')]
    match = [rows for rows in tables if rows and rows[0] ==
             ('Код и наименование направления подготовки', 'Контрольные цифры приема')]
    if len(match) != 1:
        raise ValueError('catalog_source_structure_changed')
    rows = match[0]
    if (rows[1] != ('Очно', 'Очно-заочно', 'Заочно')
            or rows[2] != ('Всего', 'Целевые места', 'Отдельная квота',
                           'Особая квота', 'Общий конкурс') * 3):
        raise ValueError('catalog_source_structure_changed')
    offset = {'full-time': 0, 'part-time': 5, 'extramural': 10}[form]
    records = []
    for direction, *values in rows[3:]:
        item = re.fullmatch(r'(\d{2}\.03\.\d{2})\s+[–—-]\s+(.+)', direction)
        if not item:
            continue
        if len(values) != 15:
            raise ValueError('catalog_source_structure_changed')
        budget, target, separate, special, general = map(_ncsa_slots, values[offset:offset + 5])
        if not budget or budget != sum(x or 0 for x in (special, separate, target, general)):
            continue
        code, title = item.groups()
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def dgmu_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-1558')
    if (level, form) != ('05', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(text).startswith('Материалы приёмной кампании 2026 года')
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    form_header = ('Код', 'Специальность', 'Срок обучения', 'Форма обучения', 'Квалификация',
                   'Прием на бюджет', 'Прием на внебюджет')
    budget_header = ('Код', 'Специальность', 'ВСЕГО', 'За счет бюджетных ассигнований федерального бюджета',
                     'За счет бюджетных ассигнований бюджета субъекта РФ',
                     'За счет бюджетных ассигнований местного бюджета', 'Целевая квота',
                     'Особая квота', 'Отдельная квота', 'Общий конкурс')
    paid_header = ('Код', 'Специальность', 'Платные места', 'Отдельный конкурс для иностранных граждан')
    tables = [list(map(_friend_b_cells, table.find_all('tr'))) for table in doc.find_all('table')]
    match = {rows[0]: rows[1:] for rows in tables if rows and rows[0] in
             (form_header, budget_header, paid_header)}
    if set(match) != {form_header, budget_header, paid_header}:
        raise ValueError('catalog_source_structure_changed')
    forms = {(row[0], row[1]): row[3] for row in match[form_header]}
    paid_rows = {(row[0], row[1]): row[2:] for row in match[paid_header]}
    records = []
    for code, title, *values in match[budget_header]:
        if not re.fullmatch(r'\d{2}\.05\.\d{2}', code) or forms.get((code, title)) != 'очная':
            raise ValueError('catalog_source_structure_changed')
        budget, federal, regional, local, target, special, separate, general = map(int, values)
        if budget != federal + regional + local or budget != general + target + special + separate:
            continue
        paid, foreign = map(int, paid_rows[code, title])
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target,
                             paid=paid, foreign=foreign)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['altstu-places-2026-v1'] = altstu_places_2026
EXTRACTORS['bstu-shukhov-places-2026-v1'] = bstu_shukhov_places_2026
EXTRACTORS['dgmu-places-2026-v1'] = dgmu_places_2026


def bspu_akmulla_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-14')
    if hashlib.sha256(body).hexdigest() != '35341f4c07e516b6dc447e323b3c7a3bc58c2216d3fbcc60812f2ce24b372f78':
        raise ValueError('catalog_source_structure_changed')
    # Signed scan, direction totals by form. Profiles and their direction totals overlap.
    rows = (
        ('03.03.01', 'Прикладные математика и физика', (15, 2, 2), None, None),
        ('05.03.06', 'Экология и природопользование', (15, 2, 2), None, None),
        ('06.03.01', 'Биология', (30, 4, 4), None, None),
        ('09.03.02', 'Информационные системы и технологии', (15, 2, 2), None, None),
        ('09.03.03', 'Прикладная информатика', None, (17, 2, 2), None),
        ('11.03.04', 'Электроника и наноэлектроника', (22, 3, 3), None, None),
        ('39.03.02', 'Социальная работа', None, None, (20, 2, 2)),
        ('44.03.01', 'Педагогическое образование', (105, 11, 11), (20, 2, 2), (228, 26, 26)),
        ('44.03.02', 'Психолого-педагогическое образование', (74, 8, 8), None, (70, 7, 7)),
        ('44.03.03', 'Специальное (дефектологическое) образование', (25, 3, 3), None, (45, 5, 5)),
        ('44.03.04', 'Профессиональное обучение (по отраслям)', (70, 8, 8), None, (60, 7, 7)),
        ('44.03.05', 'Педагогическое образование (с двумя профилями подготовки)', (356, 37, 37), None, None),
        ('45.03.02', 'Лингвистика', (30, 3, 3), None, None),
        ('44.05.01', 'Педагогика и психология девиантного поведения', (22, 3, 3), None, None),
    )
    column = {'full-time': 0, 'part-time': 1, 'extramural': 2}[form]
    records = []
    for code, title, *forms in rows:
        values = forms[column]
        if code.split('.')[1] != level or values is None:
            continue
        budget, special, separate = values
        record = _friend_b_program(code, title, form, budget, None, separate, special, None)
        _attach_place_groups(record, review, code, form, title, special=special, separate=separate)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def viepp_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-110167')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    if hashlib.sha256(body).hexdigest() != '7960eb81c603d7812b6ec08ba0fd99f9ae5cd7e385b0100f72743712d03ffa77':
        raise ValueError('catalog_source_structure_changed')
    # Verified against the signed annex to order No. 43п, dated 14 April 2026.
    rows = (
        ('full-time', '44.03.02',
         'Психолого-педагогическое сопровождение образования и педагогическая деятельность в дошкольном образовании',
         15, 10, 2, 2, 1),
        ('full-time', '44.03.02', 'Психология и безопасность педагогики в цифровой среде', 10, 7, 1, 1, 1),
        ('full-time', '44.03.04', 'Индустриальная педагогика', 25, 16, 3, 3, 3),
        ('extramural', '44.03.04', 'Индустриальная педагогика', 25, 16, 3, 3, 3),
    )
    records = []
    for row_form, code, title, budget, general, special, separate, target in rows:
        if row_form != form:
            continue
        if budget != general + special + separate + target:
            raise ValueError('catalog_invalid_places')
        record = _friend_b_program(code, title, form, budget, None, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['bspu-akmulla-places-2026-v1'] = bspu_akmulla_places_2026
PDF_EXTRACTORS['viepp-places-2026-v1'] = viepp_places_2026


def volgmed_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-1597')
    if form != 'full-time':
        raise ValueError('catalog_university_scope_mismatch')
    if hashlib.sha256(body).hexdigest() != '93e90627688139c677189e472c83204307b8d371c695d835a94f5714d48112e2':
        raise ValueError('catalog_source_structure_changed')
    # Codes verified against the university's 2026 examination list, SHA-256
    # 83d14e78838ef0040db93ddbaf834afe7d1776e8f67606ffd6c26cacc925bc1c.
    rows = (
        ('12.03.04', 'Биотехнические системы и технологии', 25, None, 3, 3, 19, 10, 10, None, None),
        ('06.03.01', 'Биология (генетика, биохимия)', 25, None, 3, 3, 19, 10, 10, None, None),
        ('37.05.01', 'Клиническая психология', 60, 20, 6, 6, 28, 24, 24, None, None),
        ('31.05.01', 'Лечебное дело', 313, 249, 32, 32, 0, 730, 200, 230, 300),
        ('32.05.01', 'Медико-профилактическое дело', 40, 12, 4, 4, 20, 15, 15, None, None),
        ('30.05.01', 'Медицинская биохимия', 35, 5, 4, 4, 22, 20, 20, None, None),
        ('31.05.02', 'Педиатрия', 215, 60, 22, 22, 111, 80, 80, None, None),
        ('31.05.03', 'Стоматология', 63, 33, 7, 7, 16, 125, 30, 30, 65),
        ('33.05.01', 'Фармация', 39, None, 4, 4, 31, 120, 20, 80, 20),
    )
    records = []
    for code, title, budget, target, special, separate, general, paid, domestic, russian, english in rows:
        if code.split('.')[1] != level:
            continue
        if budget != (target or 0) + special + separate + general or paid != domestic + (russian or 0) + (english or 0):
            raise ValueError('catalog_invalid_places')
        foreign = None if russian is None and english is None else (russian or 0) + (english or 0)
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        if foreign is not None:
            record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target,
                             paid=domestic, foreign=foreign)
        records.append(record)
    return records


PDF_EXTRACTORS['volgmed-places-2026-v1'] = volgmed_places_2026


def vlgafk_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-1741')
    if level != '03' or form == 'part-time':
        raise ValueError('catalog_university_scope_mismatch')
    heading = ('Количество мест для приема на обучение без выделения мест для целевого '
               'приёма в рамках контрольных цифр (2026-2027 уч.год)')
    button = next((node for node in doc.find_all('button')
                   if clean(node.get_text(' ', strip=True)) == heading), None)
    if button is None:
        raise ValueError('catalog_campaign_mismatch')
    table = button.find_next('table')
    if table is None:
        raise ValueError('catalog_source_structure_changed')
    rows = list(map(_friend_b_cells, table.find_all('tr')))
    if rows[1] != ('Форма обуч.', 'Бюджетные места', 'Отдельная квота', 'Особые', 'По догово рам'):
        raise ValueError('catalog_source_structure_changed')
    if rows[2] != ('Высшее образование - бакалавриат',):
        raise ValueError('catalog_source_structure_changed')
    records = []
    code = title = None
    for row in rows[3:]:
        if row == ('Высшее образование - программы магистратуры',):
            break
        if len(row) == 9:
            _, code, direction, profile, *places = row
            title = profile or direction
            if not re.fullmatch(r'\d{2}\.03\.\d{2}', code) or not title:
                raise ValueError('catalog_source_structure_changed')
        elif len(row) == 5 and code is not None:
            places = row
        else:
            raise ValueError('catalog_source_structure_changed')
        label, budget, separate, special, paid = places
        if label not in SUSU_FORMS:
            raise ValueError('catalog_source_structure_changed')
        if SUSU_FORMS[label] != form:
            continue
        budget, separate, special, paid = map(int, (budget, separate, special, paid))
        if not (budget or paid) or special + separate > budget:
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, None)
        _attach_place_groups(record, review, code, form, title,
                             special=special, separate=separate, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['vlgafk-places-2026-v1'] = vlgafk_places_2026


def amurgma_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-1578')
    if (level, form) != ('05', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    if not any('Амурская ГМА Минздрава России в 2026 году' in clean(text)
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    header = (
        'Код', 'Направление подготовки (специальности)',
        'Контрольные цифры приема (количество мест для приема на места, финансируемые из федерального бюджета)',
        'Особая квота', 'Отдельная квота', 'Квота приема на целевое обучение',
        'Основные места (общий конкурс)', 'По договорам об оказании платных образовательных услуг',
    )
    tables = [list(map(_friend_b_cells, table.find_all('tr'))) for table in doc.find_all('table')]
    match = [rows for rows in tables if rows and rows[0] == header]
    if len(match) != 1:
        raise ValueError('catalog_source_structure_changed')
    # The 2026/27 admissions rules identify both listed specialties as full-time.
    if {row[0] for row in match[0][1:]} != {'31.05.01', '31.05.02'}:
        raise ValueError('catalog_university_scope_mismatch')
    records = []
    for code, title, *values in match[0][1:]:
        budget, special, separate, target, general, paid = map(int, values)
        if budget != general + special + separate + target:
            continue
        record = _friend_b_program(code, title, form, budget, paid,
                                   separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def astgmu_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-1718')
    if (level, form) != ('05', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(text) == 'Приемная кампания 2026/2027 учебный год'
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    table = doc.select_one('#priem_kol_mest_table')
    if table is None:
        raise ValueError('catalog_source_structure_changed')
    rows = list(map(_friend_b_cells, table.find_all('tr')))
    if (rows[1] != ('Всего по КЦП', 'Основные места', 'Целевая квота', 'Особая квота',
                    'Отдельная квота', 'Основные места', 'Для иностранных граждан и лиц без гражданства')
            or rows[2] != ('Высшее образование - Специалитет',)
            or not rows[0][6].startswith('Дополнительные места по квоте Правительства РФ')):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for _, _, direction, label, *values in rows[3:]:
        match = re.fullmatch(r'(\d{2}\.05\.\d{2})\s+([^/]+)/.+', direction)
        if match is None or SUSU_FORMS.get(label) != form:
            raise ValueError('catalog_source_structure_changed')
        total, budget, general, target, special, separate, government, paid, foreign = map(_ncsa_slots, values)
        if (budget is None or budget != sum(x or 0 for x in (general, target, special, separate))
                or total != budget + sum(x or 0 for x in (government, paid, foreign))):
            continue
        code, title = match.groups()
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        if foreign is not None:
            record['admission_totals']['paid_foreign'] = foreign
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target,
                             paid=paid, foreign=foreign)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def bgpu_places_2026(doc, review):
    level, form = _friend_b_scope(review, 'miccedu-21')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(text) == 'Сроки подачи документов и зачисления на обучение в ФГБОУ ВО «БГПУ» в 2026 г.'
               for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    table = doc.select_one('#priem_kol_mest_table')
    if table is None:
        raise ValueError('catalog_source_structure_changed')
    rows = list(map(_friend_b_cells, table.find_all('tr')))
    if (rows[1] != ('Всего по КЦП', 'Основные места', 'Целевая квота', 'Особая квота',
                    'Отдельная квота') or rows[2] != ('Высшее образование - Бакалавриат',)):
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows[3:]:
        if len(row) == 1:
            break
        if len(row) != 11:
            continue
        _, group, direction, label, *values = row
        code, _, title = direction.partition(' ')
        if (SUSU_FORMS.get(label) != form or not re.fullmatch(r'\d{2}\.03\.\d{2}', code)
                or not title or re.search('иностран|ускоренн|филиал', group, re.I)):
            continue
        total, budget, general, target, special, separate, paid = map(_ncsa_slots, values)
        if (not (budget or paid) or (budget or 0) != sum(x or 0 for x in (general, target, special, separate))
                or total is None or total < (budget or 0) + (paid or 0)):
            continue
        record = _friend_b_program(code, title, form, budget, paid, separate, special, target)
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['amurgma-places-2026-v1'] = amurgma_places_2026
EXTRACTORS['astgmu-places-2026-v1'] = astgmu_places_2026
EXTRACTORS['bgpu-places-2026-v1'] = bgpu_places_2026


def bryanskstu_places_2026(body, review):
    import pdfplumber

    level, form = _friend_b_scope(review, 'miccedu-25')
    column = {'full-time': 3, 'part-time': 9, 'extramural': 15}[form]
    expected_level = {'03': 'бакалавриата', '05': 'специалитета'}[level]
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        header = clean(pdf.pages[0].extract_text() or '')
        if len(pdf.pages) != (2 if level == '03' else 1) or not all(text in header for text in (
            f'ПРОГРАММАМ {expected_level.upper()}', 'НА 2026-2027 УЧЕБНЫЙ ГОД',
        )):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages:
            tables = [t for t in page.extract_tables() if len(t[0]) == 21]
            if len(tables) != 1 or any(len(row) != 21 for row in tables[0]):
                raise ValueError('catalog_source_structure_changed')
            rows = [tuple(clean(c or '') for c in row) for row in tables[0]]
            if (rows[0][1] != f'Образовательная программа {expected_level}'
                    or rows[1][3::6] != ('очная', 'очно-заочная', 'заочная')
                    or rows[3][column] != 'всего мест'
                    or rows[4][column + 1] != 'основной конкурс'
                    or rows[5][column + 2:column + 5] != ('особая', 'целе вая', 'отдель ная')
                    or rows[2][column + 5] != 'плат но'):
                raise ValueError('catalog_source_structure_changed')
            for row in rows[6:]:
                code, direction, profile = row[:3]
                if not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code):
                    continue
                title = re.sub(r'^профиль\s*[-–—]\s*', '', profile, flags=re.I) or direction
                seats = row[column:column + 6]
                if any(value not in ('', '-', '–', '—') and not value.isdecimal() for value in seats):
                    continue
                budget, general, special, target, separate, paid = map(_ncsa_slots, seats)
                if (not title or not (budget or paid)
                        or (budget or 0) != sum(x or 0 for x in (general, special, target, separate))):
                    continue
                record = _friend_b_program(code, title, form, budget, paid,
                                           separate, special, target)
                _attach_place_groups(record, review, code, form, title, general=general,
                                     special=special, separate=separate, target=target, paid=paid)
                records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['bryanskstu-places-2026-v1'] = bryanskstu_places_2026


def mspi_budget_places_2026(body, review):
    from io import BytesIO
    from pypdf import PdfReader

    if _friend_b_scope(review, 'miccedu-1960') != ('03', 'full-time'):
        raise ValueError('catalog_university_scope_mismatch')
    pdf = PdfReader(BytesIO(body), strict=True)
    if len(pdf.pages) != 1:
        raise ValueError('catalog_source_structure_changed')
    lines = pdf.pages[0].extract_text(extraction_mode='layout').splitlines()
    heading = ' '.join(clean(line) for line in lines)
    if ('на 2026-2027 учебный год' not in heading or '(без указания квот)' not in heading
            or 'Очная форма обучения' not in heading or 'БАКАЛАВРИАТ' not in heading):
        raise ValueError('catalog_campaign_mismatch')
    first_row = lines.index(next(line for line in lines if line.strip() == 'БАКАЛАВРИАТ')) + 1
    entries = []
    for line in lines[first_row:]:
        if not line.strip() or line.lstrip().startswith('Факультет '):
            continue
        row = re.split(r' {8,}(?=\d+$)', line.strip())
        title = clean(row[0])
        if re.match(r'^\d{2}\.03\.\d{2} ', title):
            code, title = title.split(' ', 1)
            entries.append((code, [], []))
        if not entries or not title:
            raise ValueError('catalog_source_structure_changed')
        _, parts, seats = entries[-1]
        parts.append(title)
        if len(row) == 2:
            seats.append(_friend_b_number(row[1]))
    if len(entries) != 5 or any(len(seats) != 1 for _, _, seats in entries):
        raise ValueError('catalog_source_structure_changed')
    return [
        _friend_b_program(code, re.sub(r'(?<=\w)- (?=\w)', '-', ' '.join(parts)),
                          'full-time', seats[0], None, None, None, None)
        for code, parts, seats in entries
    ]


PDF_EXTRACTORS['mspi-budget-places-2026-v1'] = mspi_budget_places_2026


# Order No. 38 of 27 March 2026, pages 2–3. The PDF has no text layer.
# Preserve the row transcription under the exact document hash; do not apply it to a new scan.
MSPI_PAID_SCAN_SHA256 = '354d6c77cee57f841b2b497b30eac78f6261e69d3a749febe2d7a9ee144d3d24'
MSPI_PAID_SCAN_ROWS = (
    ('44.03.03', 'Специальное (дефектологическое) образование', 'Логопедия', 25, 30, 25),
    ('44.03.03', 'Специальное (дефектологическое) образование', 'Дефектология', 25, 30, 25),
    ('44.03.03', 'Специальное (дефектологическое) образование', 'Специальная дошкольная педагогика и психология', 10, 10, 10),
    ('44.03.03', 'Специальное (дефектологическое) образование', 'Специальная психология', 15, None, None),
    ('44.03.02', 'Психолого-педагогическое образование', 'Психолого-педагогическое сопровождение инклюзивного образования', 20, 15, 15),
    ('44.03.01', 'Педагогическое образование', 'Начальное образование', 25, None, 25),
    ('44.03.01', 'Педагогическое образование', 'Английский язык. Медиакоммуникации', 25, None, None),
    ('44.03.01', 'Педагогическое образование', 'Русский язык и литература. Медиакоммуникации', 25, None, None),
    ('44.03.02', 'Психолого-педагогическое образование', 'Психология и социальная педагогика', None, None, 25),
    ('44.03.02', 'Психолого-педагогическое образование', 'Практическая психология', 23, 10, None),
    ('37.03.01', 'Психология', 'Практическая психология', 2, 15, None),
)
MSPI_BUDGET_PROFILE_IDS = frozenset({
    ('44.03.01', 'Начальное образование'),
    ('44.03.01', 'Английский язык. Медиакоммуникации'),
    ('44.03.01', 'Русский язык и литература. Медиакоммуникации'),
    ('44.03.02', 'Психолого-педагогическое сопровождение инклюзивного образования'),
    ('44.03.02', 'Практическая психология'),
})


def mspi_paid_places_2026(body, review):
    level, form = _friend_b_scope(review, 'miccedu-1960')
    if level != '03':
        raise ValueError('catalog_university_scope_mismatch')
    if hashlib.sha256(body).hexdigest() != MSPI_PAID_SCAN_SHA256:
        raise ValueError('catalog_source_structure_changed')
    form_column = ('full-time', 'part-time', 'extramural').index(form)
    records = []
    for code, programme, profile, *places in MSPI_PAID_SCAN_ROWS:
        seats = places[form_column]
        # Five full-time programmes already have a source-backed budget record.
        if seats is None or (form == 'full-time' and (code, profile) in MSPI_BUDGET_PROFILE_IDS):
            continue
        title = f'{programme}, профиль: {profile}'
        record = _friend_b_program(code, title, form, None, seats, None, None, None)
        _attach_place_groups(record, review, code, form, title, paid=seats)
        records.append(record)
    return records


PDF_EXTRACTORS['mspi-paid-places-2026-v1'] = mspi_paid_places_2026


def _dated_vikon_places_2026(doc, review, university_id, campaign_heading):
    level, form = _friend_b_scope(review, university_id)
    if not any(clean(text) == campaign_heading for text in doc.stripped_strings):
        raise ValueError('catalog_campaign_mismatch')
    section = 'Высшее образование - Бакалавриат' if level == '03' else 'Высшее образование - Специалитет'
    table_rows = [list(map(_friend_b_cells, table.find_all('tr')))
                  for table in doc.select('table[id="priem_kol_mest_table"]')]
    matching = [rows for rows in table_rows if len(rows) > 2 and rows[2] == (section,)]
    if not matching:
        raise ValueError('catalog_incomplete_document')
    if len(matching) != 1 or matching[0][1] != (
        'Всего по КЦП', 'Основные места', 'Целевая квота', 'Особая квота', 'Отдельная квота',
    ):
        raise ValueError('catalog_source_structure_changed')
    directions = {}
    for row in matching[0][3:]:
        if len(row) != 11:
            raise ValueError('catalog_source_structure_changed')
        _, _, direction, label, *values = row
        code, _, title = direction.partition(' ')
        if (not re.fullmatch(rf'\d{{2}}\.{level}\.\d{{2}}', code)
                or not title or label not in SUSU_FORMS):
            raise ValueError('catalog_source_structure_changed')
        directions.setdefault((code, title), []).append((SUSU_FORMS[label], *map(_ncsa_slots, values)))
    records = []
    for (code, title), programmes in directions.items():
        stated_totals = {row[1] for row in programmes}
        if (len(stated_totals) != 1
                or sum((row[2] or 0) + (row[-1] or 0) for row in programmes) not in stated_totals
                or len({row[0] for row in programmes}) != len(programmes)):
            continue
        for row_form, _, budget, general, target, special, separate, paid in programmes:
            if row_form != form or not (budget or paid):
                continue
            if (budget or 0) != sum(x or 0 for x in (general, target, special, separate)):
                continue
            record = _friend_b_program(code, title, form, budget, paid,
                                       separate, special, target)
            _attach_place_groups(record, review, code, form, title, general=general,
                                 special=special, separate=separate, target=target, paid=paid)
            records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


def belgau_places_2026(doc, review):
    return _dated_vikon_places_2026(doc, review, 'miccedu-1675',
                                   'Приемная кампания на 2026/2027 учебный год')


def bashgmu_places_2026(doc, review):
    return _dated_vikon_places_2026(doc, review, 'miccedu-1731',
                                   'Приемная кампания на 2026-2027 учебный год')


EXTRACTORS['belgau-places-2026-v1'] = belgau_places_2026
EXTRACTORS['bashgmu-places-2026-v1'] = bashgmu_places_2026


def togu_places_2026(doc, review):
    """Pacific National University's official 2026 bachelor/specialist places.

    The page publishes one table by study form with KCP, main competition,
    separate, special and target quotas and paid places for each programme.
    Every published row must close to KCP = main + separate + special + target;
    rows that do not close are conflicting source rows and stay unpublished.
    Programme markers (ЗВ/ТЗВ/Р) are annotations and are removed from titles.
    """
    if review['university_id'] != 'miccedu-288' or review['level'] not in TOGU_LEVELS.values():
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    form = review.get('study_form')
    if form not in TOGU_FORMS.values():
        raise ValueError('catalog_university_scope_mismatch')
    title = clean(doc.title.get_text(' ', strip=True)) if doc.title else ''
    text = clean(doc.get_text(' ', strip=True))
    if ('2026' not in title or 'Количество мест для приема в 2026 году' not in title
            or 'КЦП (бюджетные места)' not in text or 'Платные места' not in text):
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    section = 'full-time'
    records = []
    for row in tables[0].find_all('tr'):
        cells = row.find_all(['th', 'td'])
        values = [clean(cell.get_text(' ', strip=True)) for cell in cells]
        if not values:
            continue
        joined = ' '.join(values).lower()
        if 'очно-заочная форма' in joined:
            section = 'part-time'
            continue
        if 'заочная форма' in joined and 'очно' not in joined:
            section = 'extramural'
            continue
        if (len(values) != 10 or not re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', values[0])
                or values[3] not in TOGU_LEVELS or TOGU_LEVELS[values[3]] != review['level']
                or section != form):
            continue
        try:
            budget, general, separate, special = (int(values[index]) for index in range(4, 8))
            target = _togu_target(cells[8])
            paid = _togu_paid(values[9])
        except (ValueError, IndexError):
            continue
        if budget != general + separate + special + target:
            continue
        direction = values[1]
        if direction.count('(') > direction.count(')'):
            direction += ')'
        program = TOGU_MARKERS.sub('', values[2]).strip()
        title_text = direction if not program or direction == program else f'{direction} — {program}'
        if len(title_text) > 300:
            title_text = title_text[:299].rstrip() + '…'
        source_key = _togu_key(values[0], title_text, form)
        if any(record['source_key'] == source_key for record in records):
            continue
        totals = dict(budget_total=budget, paid_total=paid, target_quota=target,
                      special_quota=special, separate_quota=separate)
        record = _record(source_key, title_text, values[0], form, totals)
        if budget > 0:
            record['funding'], record['seats'] = 'budget', budget
        elif paid > 0:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, values[0], form, title_text,
                             general=general, special=special, separate=separate,
                             target=target, paid=paid)
        records.append(record)
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['togu-places-2026-v1'] = togu_places_2026


VYATKA_LEVELS = {'bachelor': '03', 'specialist': '05'}
VYATKA_EXPECTED = {
    'bachelor': (41, 1239, 123, 140, 140, 573, 166),
    'specialist': (6, 113, 7, 13, 13, 122, 23),
}


def _vyatka_places(value):
    value = clean(value)
    if value in ('', '-', '—'):
        return 0
    if not re.fullmatch(r'\d{1,6}', value):
        return None
    return int(value)


def vyatka_plan_2026(body, review):
    """Vyatka State University's official 2026 full-time place plan.

    The PDF publishes one row per programme with total KCP places, target,
    special and separate quotas and contract places. The scanned first page
    (bachelor rows 1-7) has no text layer and is not published; the part-time,
    extramural and distance-learning sections and master's rows are outside
    this full-time review. Every published row closes to its quotas plus the
    general-competition remainder.
    """
    import pdfplumber

    if review['university_id'] != 'miccedu-50' or review['level'] not in VYATKA_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = pdfplumber.open(BytesIO(body))
    except Exception as error:
        raise ValueError('catalog_invalid_pdf') from error
    try:
        if len(pdf.pages) < 6:
            raise ValueError('catalog_source_structure_changed')
        records = []
        for page in pdf.pages[:6]:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean(cell) if cell else '' for cell in row]
                    if len(cells) == 8 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[1]):
                        code = cells[1]
                        title = clean(cells[2])
                        budget, target, special, separate, paid = [
                            _vyatka_places(value) for value in cells[3:8]]
                    elif len(cells) == 4 and re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', cells[1]):
                        code = cells[1]
                        title = clean(cells[2])
                        budget = target = special = separate = 0
                        paid = _vyatka_places(cells[3])
                    else:
                        continue
                    if None in (budget, target, special, separate, paid):
                        continue
                    if code.split('.')[1] != VYATKA_LEVELS[review['level']]:
                        continue
                    if budget < target + special + separate:
                        raise ValueError('catalog_source_structure_changed')
                    if not budget and not paid:
                        continue
                    general = budget - target - special - separate
                    key = f'{code}:{title}:full-time'
                    if len(title) > 250:
                        title = title[:249].rstrip() + '…'
                        key = f'{code}:{title}:full-time'
                    if (not title or len(title) > 300 or len(key) > 300
                            or any(record['source_key'] == key for record in records)):
                        raise ValueError('catalog_program_identity_ambiguous')
                    totals = dict(budget_total=budget, paid_total=paid,
                                  special_quota=special, separate_quota=separate,
                                  target_quota=target)
                    record = _record(key, title, code, 'full-time', totals)
                    if budget:
                        record['funding'], record['seats'] = 'budget', budget
                    else:
                        record['funding'], record['seats'] = 'paid', paid
                    _attach_place_groups(record, review, code, 'full-time', title,
                                         general=general, special=special,
                                         separate=separate, target=target, paid=paid)
                    records.append(record)
    finally:
        pdf.close()
    expected = VYATKA_EXPECTED[review['level']]
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['vyatka-plan-2026-v1'] = vyatka_plan_2026


KURSK_LEVELS = {'bachelor': '03', 'specialist': '05'}
KURSK_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time', 'заочная': 'extramural'}
KURSK_EXPECTED = {
    'bachelor': (77, 1014, 98, 127, 127, 1003, 285),
    'specialist': (3, 15, 0, 2, 2, 76, 6),
}


def _review_count(value, allow_star=False):
    value = clean(value)
    if allow_star:
        value = value.rstrip('*').strip()
    if value in ('', '-', '–', '—'):
        return 0
    if not re.fullmatch(r'\d{1,6}', value):
        return None
    return int(value)


def _review_source_key(code, title, form):
    key = f'{code}:{title}:{form}'
    if len(key) > 300:
        overflow = len(key) - 300
        if overflow >= len(title):
            raise ValueError('catalog_program_identity_ambiguous')
        title = title[:len(title) - overflow - 1].rstrip() + '…'
        key = f'{code}:{title}:{form}'
    if len(key) > 300:
        raise ValueError('catalog_program_identity_ambiguous')
    return title, key


def kursk_plan_2026(doc, review):
    """Kursk State University's 2026 head-university place table.

    The page publishes one table per level with per-form rows. Each row's KCP
    total closes to its main, target, special and separate columns, and paid
    places are a separate published column. The group-level "Всего" column is
    not used as a per-form total.
    """
    if review['university_id'] != 'miccedu-114' or review['level'] not in KURSK_LEVELS:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    index = 0 if review['level'] == 'bachelor' else 1
    if len(tables) <= index:
        raise ValueError('catalog_source_structure_changed')
    table = tables[index]
    rows = table.find_all('tr')
    if len(rows) < 3 or 'Контрольные цифры приема (КЦП)' not in clean(rows[0].get_text(' ', strip=True)):
        raise ValueError('catalog_source_structure_changed')
    section = clean(rows[2].get_text(' ', strip=True))
    if section != f"Высшее образование - {'Бакалавриат' if review['level'] == 'bachelor' else 'Специалитет'}":
        raise ValueError('catalog_source_structure_changed')
    records = []
    for row in rows:
        cells = row.find_all(['td', 'th'], recursive=False)
        values = [clean(cell.get_text(' ', strip=True)) for cell in cells]
        if len(values) != 11:
            continue
        match = re.match(r'(\d{2}\.\d{2}\.\d{2})', values[1])
        if not match:
            continue
        code = match.group(1)
        if code.split('.')[1] != KURSK_LEVELS[review['level']]:
            continue
        form = KURSK_FORMS.get(values[3])
        if form is None:
            raise ValueError('catalog_source_structure_changed')
        kcp, general, target, special, separate, paid = [
            _review_count(value) for value in values[5:11]]
        if None in (kcp, general, target, special, separate, paid):
            raise ValueError('catalog_source_structure_changed')
        if kcp != general + target + special + separate:
            raise ValueError('catalog_source_structure_changed')
        title, key = _review_source_key(code, values[1], form)
        if any(record['source_key'] == key for record in records):
            raise ValueError('catalog_program_identity_ambiguous')
        totals = dict(budget_total=kcp, paid_total=paid, special_quota=special,
                      separate_quota=separate, target_quota=target)
        record = _record(key, title, code, form, totals)
        if kcp:
            record['funding'], record['seats'] = 'budget', kcp
        elif paid:
            record['funding'], record['seats'] = 'paid', paid
        else:
            continue
        _attach_place_groups(record, review, code, form, title, general=general,
                             special=special, separate=separate, target=target, paid=paid)
        records.append(record)
    expected = KURSK_EXPECTED[review['level']]
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['kursk-plan-2026-v1'] = kursk_plan_2026


KHAKASSIA_FORMS = ('full-time', 'extramural', 'part-time')
KHAKASSIA_EXPECTED = {'bachelor': (38, 657, 183, 74, 74, 420, 147)}


def khakassia_plan_2026(doc, review):
    """Khakassia State University's 2026 head-university place table.

    Each row publishes the all-form total and the separate, special, target
    and general-competition columns for full-time, extramural and part-time
    study, plus paid places per form. One row whose published total does not
    close to its columns (44.03.03) is omitted and named in the review.
    """
    if review['university_id'] != 'miccedu-322' or review['level'] != 'bachelor':
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    tables = doc.find_all('table')
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    rows = tables[0].find_all('tr')
    if len(rows) < 3:
        raise ValueError('catalog_source_structure_changed')
    header = [clean(cell.get_text(' ', strip=True))
              for cell in rows[0].find_all(['td', 'th'], recursive=False)]
    if len(header) != 6 or header[0] != 'Код' or header[4] != 'Контрольные цифры приема':
        raise ValueError('catalog_source_structure_changed')
    records = []
    skipped = []
    for row in rows:
        cells = row.find_all(['td', 'th'], recursive=False)
        values = [clean(cell.get_text(' ', strip=True)) for cell in cells]
        if len(values) != 18:
            continue
        match = re.match(r'(\d{2}\.\d{2}\.\d{2})', values[0])
        if not match:
            continue
        code = match.group(1)
        if code.split('.')[1] != '03':
            continue
        total = _review_count(values[2], allow_star=True)
        numbers = [_review_count(value, allow_star=True) for value in values[3:18]]
        if total is None or None in numbers or total != sum(numbers):
            skipped.append(code)
            continue
        for index, form in enumerate(KHAKASSIA_FORMS):
            separate, special, target, general, paid = (
                numbers[index], numbers[3 + index], numbers[6 + index],
                numbers[9 + index], numbers[12 + index])
            budget = separate + special + target + general
            if not budget and not paid:
                continue
            title, key = _review_source_key(code, values[1], form)
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=budget, paid_total=paid,
                          special_quota=special, separate_quota=separate,
                          target_quota=target)
            record = _record(key, title, code, form, totals)
            if budget:
                record['funding'], record['seats'] = 'budget', budget
            else:
                record['funding'], record['seats'] = 'paid', paid
            _attach_place_groups(record, review, code, form, title,
                                 general=general, special=special,
                                 separate=separate, target=target, paid=paid)
            records.append(record)
    if skipped != ['44.03.03']:
        raise ValueError('catalog_source_structure_changed')
    expected = KHAKASSIA_EXPECTED['bachelor']
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


EXTRACTORS['khakassia-plan-2026-v1'] = khakassia_plan_2026


SPBGU_FORMS = {'очная': 'full-time', 'очно-заочная': 'part-time',
               'заочная': 'extramural'}
SPBGU_EXPECTED = {
    'bachelor': (106, 2511, 2597),
    'specialist': (13, 260, 290),
}


def spbgu_program_list_2026(body, review):
    """Saint Petersburg State University's 2026 programme place list.

    The PDF publishes the federal-budget KCP total and the contract-place plan
    for every programme. Quotas are published in a separate official document
    and are not reconstructed here, so this review records aggregate totals
    without competition groups.
    """
    import pdfplumber

    if review['university_id'] != 'miccedu-1771' or review['level'] not in SPBGU_EXPECTED:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026:
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = pdfplumber.open(BytesIO(body))
    except Exception as error:
        raise ValueError('catalog_invalid_pdf') from error
    try:
        if len(pdf.pages) != 1:
            raise ValueError('catalog_source_structure_changed')
        text = clean(pdf.pages[0].extract_text() or '')
        if ('в 2026 году по программам бакалавриата' not in text
                or 'План приема' not in text
                or 'Контрольные' not in text or 'цифры приема' not in text):
            raise ValueError('catalog_campaign_mismatch')
        records = []
        for table in pdf.pages[0].extract_tables():
            for row in table:
                cells = [clean(cell) if cell else '' for cell in row]
                if len(cells) < 5:
                    continue
                match = re.match(r'(\d{2}\.\d{2}\.\d{2})\b', cells[0])
                if not match:
                    continue
                code = match.group(1)
                if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
                    continue
                form = SPBGU_FORMS.get(cells[2].replace('- ', '-').replace(' -', '-'))
                if form is None:
                    raise ValueError('catalog_source_structure_changed')
                budget = _review_count(cells[3])
                paid = _review_count(cells[4])
                if budget is None or paid is None:
                    raise ValueError('catalog_source_structure_changed')
                if not budget and not paid:
                    continue
                title, key = _review_source_key(code, cells[1], form)
                if any(record['source_key'] == key for record in records):
                    raise ValueError('catalog_program_identity_ambiguous')
                totals = dict(budget_total=budget, paid_total=paid)
                records.append(_record(key, title, code, form, totals))
    finally:
        pdf.close()
    expected = SPBGU_EXPECTED[review['level']]
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['spbgu-program-list-2026-v1'] = spbgu_program_list_2026


MSU_EXPECTED = {
    'bachelor': (63, 2395, 45, 255, 255, 3056, 223),
    'specialist': (21, 1543, 13, 161, 161, 709, 90),
}


def msu_plan_2026(body, review):
    """Lomonosov Moscow State University's 2026 full-time place plan.

    The PDF publishes Moscow faculty rows and branch-campus sections. Branch
    rows (Филиалы МГУ) and aggregate UGSN rows ending .00 are excluded. Quota
    rows are summed per programme and the general-competition remainder is the
    published budget total minus the published quotas.
    """
    import pdfplumber

    if review['university_id'] != 'miccedu-1725' or review['level'] not in MSU_EXPECTED:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = pdfplumber.open(BytesIO(body))
    except Exception as error:
        raise ValueError('catalog_invalid_pdf') from error
    try:
        if len(pdf.pages) < 30:
            raise ValueError('catalog_source_structure_changed')
        first = clean(pdf.pages[0].extract_text() or '').lower()
        if 'контрольные цифры' not in first or 'бакалавриата' not in first or 'специалитета' not in first:
            raise ValueError('catalog_campaign_mismatch')
        entries = []
        current = None
        faculty = None
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean(cell) if cell else '' for cell in row]
                    if not cells:
                        continue
                    first_cell = cells[0]
                    second = cells[1] if len(cells) > 1 else ''
                    if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', first_cell):
                        if first_cell.endswith('.00'):
                            current = None
                            continue
                        if len(cells) < 4:
                            raise ValueError('catalog_source_structure_changed')
                        budget = _review_count(cells[2])
                        paid = _review_count(cells[3])
                        if budget is None or paid is None:
                            raise ValueError('catalog_source_structure_changed')
                        current = dict(code=first_cell, raw=second, budget=budget,
                                       paid=paid, special=0, separate=0, target=0,
                                       faculty=faculty)
                        entries.append(current)
                    elif current is not None and not first_cell and second.lower().startswith('в том числе'):
                        value = _review_count(cells[2]) if len(cells) > 2 else None
                        if value is None:
                            raise ValueError('catalog_source_structure_changed')
                        low = second.lower()
                        if 'особой квоте' in low:
                            current['special'] += value
                        elif 'отдельной квоте' in low:
                            current['separate'] += value
                        elif 'целевой квоте' in low:
                            current['target'] += value
                        else:
                            raise ValueError('catalog_source_structure_changed')
                    elif (current is not None and not first_cell
                          and (second.startswith('Направление подготовки')
                               or second.startswith('Специальность'))):
                        if len(cells) < 4:
                            raise ValueError('catalog_source_structure_changed')
                        budget = _review_count(cells[2])
                        paid = _review_count(cells[3])
                        if budget is None or paid is None:
                            raise ValueError('catalog_source_structure_changed')
                        current = dict(code=current['code'], raw=second, budget=budget,
                                       paid=paid, special=0, separate=0, target=0,
                                       faculty=faculty)
                        entries.append(current)
                    elif first_cell and not second.lower().startswith('в том числе'):
                        if first_cell.startswith('Факультет,'):
                            continue
                        faculty = first_cell
                        current = None
                    elif not first_cell and second:
                        current = None
        records = []
        for entry in entries:
            if entry['faculty'] and 'Филиал' in entry['faculty']:
                continue
            code = entry['code']
            if code.split('.')[1] != ('03' if review['level'] == 'bachelor' else '05'):
                continue
            raw = entry['raw']
            if 'очно-заочная форма' in raw:
                form = 'part-time'
            elif 'заочная форма' in raw:
                form = 'extramural'
            elif 'очная форма' in raw:
                form = 'full-time'
            else:
                raise ValueError('catalog_source_structure_changed')
            if form != 'full-time':
                raise ValueError('catalog_university_scope_mismatch')
            if entry['budget'] < entry['special'] + entry['separate'] + entry['target']:
                raise ValueError('catalog_source_structure_changed')
            general = entry['budget'] - entry['special'] - entry['separate'] - entry['target']
            base = re.sub(r'\s*\((?:очно-заочная|заочная|очная) форма[^()]*\)\s*$', '', raw)
            title = f"{base} — {entry['faculty']}" if entry['faculty'] else base
            title, key = _review_source_key(code, title, form)
            if any(record['source_key'] == key for record in records):
                raise ValueError('catalog_program_identity_ambiguous')
            totals = dict(budget_total=entry['budget'], paid_total=entry['paid'],
                          special_quota=entry['special'],
                          separate_quota=entry['separate'],
                          target_quota=entry['target'])
            record = _record(key, title, code, form, totals)
            if entry['budget']:
                record['funding'], record['seats'] = 'budget', entry['budget']
            elif entry['paid']:
                record['funding'], record['seats'] = 'paid', entry['paid']
            else:
                continue
            _attach_place_groups(record, review, code, form, title,
                                 general=general, special=entry['special'],
                                 separate=entry['separate'], target=entry['target'],
                                 paid=entry['paid'])
            records.append(record)
    finally:
        pdf.close()
    expected = MSU_EXPECTED[review['level']]
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['msu-plan-2026-v1'] = msu_plan_2026


ZABGU_EXPECTED = {
    'bachelor': (33, 826, 146, 93, 218, 447, 110),
    'specialist': (8, 153, 2, 18, 39, 44, 28),
}


def zabgu_full_time_2026(body, review):
    """Zabaykalsky State University's 2026 full-time KCP table.

    The PDF publishes budget total, separate, special, target and general
    competition columns with a paid total. Five bachelor programme rows whose
    published budget total does not close to the published quota columns are
    omitted and named in the review.
    """
    import pdfplumber

    if review['university_id'] != 'miccedu-328' or review['level'] not in ZABGU_EXPECTED:
        raise ValueError('catalog_university_scope_mismatch')
    if review['year'] != 2026 or review.get('study_form') != 'full-time':
        raise ValueError('catalog_campaign_mismatch')
    try:
        pdf = pdfplumber.open(BytesIO(body))
    except Exception as error:
        raise ValueError('catalog_invalid_pdf') from error
    try:
        if len(pdf.pages) != 4:
            raise ValueError('catalog_source_structure_changed')
        first = clean(pdf.pages[0].extract_text() or '')
        if '2026/2027' not in first or 'ПЛАН ПРИЕМА' not in first:
            raise ValueError('catalog_campaign_mismatch')
        blocks = []
        current = None
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cells = [clean(cell) if cell else '' for cell in row]
                    if len(cells) < 9:
                        continue
                    first_cell, second = cells[0], cells[1]
                    if first_cell == 'Код' or second.startswith('Направления'):
                        continue
                    if first_cell.startswith('ИТОГО') or second.startswith('ИТОГО'):
                        current = None
                        continue
                    if (first_cell in ('СПЕЦИАЛИТЕТ', 'БАКАЛАВРИАТ')
                            or second in ('СПЕЦИАЛИТЕТ', 'БАКАЛАВРИАТ')):
                        current = None
                        continue
                    if re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', first_cell):
                        current = dict(code=first_cell, rows=[])
                        blocks.append(current)
                        current['rows'].append(cells)
                    elif not first_cell and current is not None and second:
                        current['rows'].append(cells)
        records = []
        skipped = {'bachelor': 0, 'specialist': 0}
        for block in blocks:
            code = block['code']
            level = 'bachelor' if code.split('.')[1] == '03' else 'specialist'
            parent = block['rows'][0]
            profiles = block['rows'][1:]
            for cells in (profiles or [parent]):
                title = f"{parent[1]}: {cells[1]}" if profiles else parent[1]
                budget, separate, special, target, general, paid, total = [
                    _review_count(value) for value in cells[2:9]]
                if None in (budget, separate, special, target, general, paid, total):
                    raise ValueError('catalog_source_structure_changed')
                if total != budget + paid or budget != separate + special + target + general:
                    skipped[level] += 1
                    continue
                if level != review['level'] or (not budget and not paid):
                    continue
                title, key = _review_source_key(code, title, 'full-time')
                if any(record['source_key'] == key for record in records):
                    raise ValueError('catalog_program_identity_ambiguous')
                totals = dict(budget_total=budget, paid_total=paid,
                              special_quota=special, separate_quota=separate,
                              target_quota=target)
                record = _record(key, title, code, 'full-time', totals)
                if budget:
                    record['funding'], record['seats'] = 'budget', budget
                else:
                    record['funding'], record['seats'] = 'paid', paid
                _attach_place_groups(record, review, code, 'full-time', title,
                                     general=general, special=special,
                                     separate=separate, target=target, paid=paid)
                records.append(record)
    finally:
        pdf.close()
    if skipped != {'bachelor': 5, 'specialist': 0}:
        raise ValueError('catalog_source_structure_changed')
    expected = ZABGU_EXPECTED[review['level']]
    observed = (len(records),
                sum(record['admission_totals']['budget_total'] for record in records),
                sum(record['admission_totals']['target_quota'] for record in records),
                sum(record['admission_totals']['special_quota'] for record in records),
                sum(record['admission_totals']['separate_quota'] for record in records),
                sum(record['admission_totals']['paid_total'] for record in records),
                sum(len(record['groups']) for record in records))
    if observed != expected:
        raise ValueError('catalog_source_structure_changed')
    if not records:
        raise ValueError('catalog_incomplete_document')
    return records


PDF_EXTRACTORS['zabgu-full-time-2026-v1'] = zabgu_full_time_2026


def sfedu_rostov_plan_2026(doc, review):
    """Read standalone programme totals from the Rostov campus plan."""
    levels = {'bachelor': ('Направления подготовки', 'бакалавриата', 'направления подготовки',
                           '03', ' и его филиалах'),
              'specialist': ('Специальности', 'специалитета', 'специальности', '05', '')}
    if (review['university_id'], review['year']) != ('miccedu-337', 2026) or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    intro, level, label, segment, branches = levels[review['level']]
    heading = (
        f'{intro}, количество мест в рамках контрольных цифр приема и количество мест '
        'по договорам об оказании платных образовательных услуг по образовательным '
        f'программам высшего образования - программам {level} в ФГАОУ ВО "Южный федеральный университет"'
        f'{branches} в 2026 г.'
    )
    tables = [table for table in doc.select('table.sheet0')
              if (caption := table.find_previous('h4')) and clean(caption.get_text(' ', strip=True)) == heading]
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')

    rows = [tr.find_all(['td', 'th'], recursive=False) for tr in tables[0].select('tr')]
    header = [(f'Код НП/УГНС и наименование {label}', 2, 1),
              ('Наименование образовательной программы', 2, 1), ('Форма обучения', 2, 1),
              ('Количество мест', 1, 5), ('Перечень вступительных испытаний и минимальные баллы ГБ/ПВЗ*', 1, 2),
              ('Стоимость обучения в год при приеме в 2026 г. (руб.)', 2, 1),
              ('Наименование структурного подразделения, место реализации', 2, 1)]
    subheader = ['из средств федераль- ного бюджета', 'из них особая квота', 'из них отдельная квота',
                 'из них целевая квота**', 'по договорам об оказании платных образовательных услуг',
                 'на базе среднего общего образования', 'на базе профессионального образования']
    if (len(rows) < 3 or
            [(clean(cell.get_text(' ', strip=True)), int(cell.get('rowspan', 1)), int(cell.get('colspan', 1)))
             for cell in rows[0]] != header or
            [clean(cell.get_text(' ', strip=True)) for cell in rows[1]] != subheader):
        raise ValueError('catalog_source_structure_changed')

    review_form = review['source_namespace'].removeprefix('rostov-plan-')
    records = []
    for cells in rows[2:]:
        spans = [(index, cell.get('rowspan'), cell.get('colspan')) for index, cell in enumerate(cells)
                 if cell.has_attr('rowspan') or cell.has_attr('colspan')]
        if (len(cells), spans) not in ((12, []), (11, [(8, None, '2')])):
            raise ValueError('catalog_source_structure_changed')
        direction, title, source_form, *places = [clean(cell.get_text(' ', strip=True)) for cell in cells[:8]]
        match = re.fullmatch(rf'(\d{{2}}\.{segment}\.(?!00)\d{{2}}) .+', direction)
        form = HSE_2026_FORMS.get(f'{source_form} форма обучения')
        if not match or not title or not form:
            raise ValueError('catalog_source_structure_changed')
        site = clean(cells[-1].get_text(' ', strip=True))
        if site.startswith('Филиал ЮФУ ') or site.endswith(', г. Таганрог'):
            continue
        if not site.endswith(', г. Ростов-на-Дону'):
            raise ValueError('catalog_university_scope_mismatch')
        if form != review_form:
            continue
        if not all(re.fullmatch(r'[0-9]{1,7}', value) for value in places):
            raise ValueError('catalog_invalid_places')
        budget, special, separate, target, paid = map(int, places)
        if special + separate + target > budget:
            raise ValueError('catalog_invalid_places')
        code = match[1]
        totals = dict(budget_total=budget, special_quota=special, separate_quota=separate,
                      target_quota=target, paid_total=paid)
        records.append(_record(f'{code}:{form}:{title}', title, code, form, totals))

    if not records or [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]:
        raise ValueError('catalog_program_identity_ambiguous')
    return records


EXTRACTORS['sfedu-rostov-plan-2026-v1'] = sfedu_rostov_plan_2026



def tversu_head_plan_2026(doc, review):
    """Preserve the official competition direction when profiles share all places."""
    if (review['university_id'], review['year']) != ('miccedu-287', 2026):
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(link.get_text(' ', strip=True)) == 'Приемная кампания на 2026/2027 учебный год'
               for link in doc.select('a[href]')):
        raise ValueError('catalog_campaign_mismatch')
    heading, segment = {'bachelor': ('Бакалавриат', '03'), 'specialist': ('Специалитет', '05')}[review['level']]
    plan = doc.select_one('#plan_priema')
    if not plan or not any('знак "-" означает, что по данному условию поступления прием не ведется'
                           == clean(note.get_text(' ', strip=True)) for note in plan.select('small')):
        raise ValueError('catalog_source_structure_changed')

    def cells(row):
        return row.find_all(['td', 'th'], recursive=False)

    def label(cell):
        return clean(cell.get_text(' ', strip=True))

    tables = [t for t in plan.select('table[id="priem_kol_mest_table"]')
              if (first := t.select_one('tbody tr')) and label(first) == f'Высшее образование - {heading}']
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    headers = [list(map(label, cells(tr))) for tr in tables[0].select('thead tr')]
    if headers != [
            ['№', 'Конкурсная группа', 'Перечень специальностей или направлений подготовки/образовательных программ',
             'Форма обучения', 'Всего', 'Контрольные цифры приема (КЦП)', 'С оплатой обучения'],
            ['Всего по КЦП', 'Основные места', 'Целевая квота', 'Особая квота', 'Отдельная квота']]:
        raise ValueError('catalog_source_structure_changed')

    forms = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}
    review_form = review['source_namespace'].removeprefix('head-plan-')
    records = []
    remaining = None
    for row in tables[0].select('tbody tr')[1:]:
        columns = cells(row)
        spans = [(i, cell.get('rowspan'), cell.get('colspan')) for i, cell in enumerate(columns)
                 if cell.has_attr('rowspan') or cell.has_attr('colspan')]
        if len(columns) != 11 or spans not in ([], [(i, '2', None) for i in (0, 1, 2, 4)]):
            raise ValueError('catalog_source_structure_changed')
        _, direction, profiles, form_name, *_ = map(label, columns)
        match = re.fullmatch(rf'(\d{{2}}\.{segment}\.(?!00)\d{{2}}) (.+)', direction)
        form = forms.get(form_name)
        if not match or not form or not profiles.startswith(match[1] + ' '):
            raise ValueError('catalog_source_structure_changed')
        total, budget, general, target, special, separate, paid = map(_places, columns[4:])
        if not label(columns[4]).isdecimal() or budget != general + target + special + separate:
            raise ValueError('catalog_invalid_places')
        if remaining is not None:
            if spans or (direction, profiles, total - budget - paid) != remaining:
                raise ValueError('catalog_invalid_places')
            remaining = None
        elif spans:
            remaining = (direction, profiles, budget + paid)
        elif total != budget + paid:
            raise ValueError('catalog_invalid_places')
        if form != review_form:
            continue
        code, direction_title = match.groups()
        # The source ties all places to the direction/form competition, even for multiple profiles.
        key = f'{code}:{form}'
        totals = dict(budget_total=budget, target_quota=target, special_quota=special,
                      separate_quota=separate, paid_total=paid)
        record = _record(key, direction_title, code, form, totals)
        _attach_place_groups(record, review, code, form, direction_title,
                             general=general, target=target, special=special, separate=separate, paid=paid)
        records.append(record)

    if remaining is not None or not records or (
            [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]):
        raise ValueError('catalog_program_identity_ambiguous')
    return records


EXTRACTORS['tversu-head-plan-2026-v1'] = tversu_head_plan_2026



def kalmgu_plan_2026(body, review):
    """Extract the main table linked under Kalmyk State's 2026/27 rules."""
    import pdfplumber

    levels = {'bachelor': ('03', 'бакалавр'), 'specialist': ('05', 'специалитет')}
    if (review['university_id'], review['year']) != ('miccedu-92', 2026) or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    segment, qualification = levels[review['level']]
    forms = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}
    review_form = review['source_namespace'].removeprefix('head-plan-')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 10 or (
                'Перечень конкурсов, условий поступления и формы обучения Бакалавриат/Специалитет'
                not in clean(pdf.pages[0].extract_text())) or (
                'образовательная программа, реализуемая на английском языке'
                not in clean(pdf.pages[-1].extract_text())):
            raise ValueError('catalog_source_structure_changed')
        for index, page in enumerate(pdf.pages[:-1]):
            tables = page.extract_tables()
            if len(tables) != 1:
                raise ValueError('catalog_source_structure_changed')
            table = tables[0]
            width = 14 if index == 0 else 13
            if len(table) < 3 or any(len(row) != width for row in table):
                raise ValueError('catalog_source_structure_changed')
            # The first page has extra vertical edges within the direction cell.
            if index == 0:
                table = [row[:2] + row[4:11] + [None] + row[11:] for row in table]
            header = [re.sub(r'\s+', '', value or '') for value in table[0]]
            quotas = [re.sub(r'\s+', '', value or '') for value in table[1]]
            if header != ['Коднаправления', 'Направлениеподготовки', 'Направленность,профиль', 'Квалификация',
                          'Формаобучения', 'КЦП', 'Квота', '', '', '', 'Заказчикицелевогообучения',
                          'Основныебюдж.места', 'Местаподоговорамобоказанииплатныхобраз.услуг'] or quotas[6:9] != [
                              'отдельная', 'особая', 'целеваядетализированная']:
                raise ValueError('catalog_source_structure_changed')
            previous = None
            for row in table[2:]:
                code, _, title, degree, form_label, budget, separate, special, target, _, _, general, paid = (
                    clean(value or '') for value in row)
                if not code and not form_label:
                    if any((budget, separate, special, target, general, paid)):
                        raise ValueError('catalog_source_structure_changed')
                    continue
                if code:
                    previous = code, title, degree.replace(' ', '')
                if previous is None or form_label not in forms:
                    raise ValueError('catalog_source_structure_changed')
                code, title, degree = previous
                if code == '35.03.07':
                    # The profile is split across pages.
                    continue
                if degree != qualification or forms[form_label] != review_form:
                    continue
                if not re.fullmatch(rf'\d{{2}}\.{segment}\.(?!00)\d{{2}}', code) or not title:
                    raise ValueError('catalog_source_structure_changed')
                values = (budget, separate, special, target, general, paid)
                if not all(re.fullmatch(r'[0-9]{1,6}|-', value) for value in values):
                    raise ValueError('catalog_invalid_places')
                budget, separate, special, target, general, paid = [
                    None if value == '-' else int(value) for value in values]
                budget_parts = (separate, special, target, general)
                if budget is not None and (None in budget_parts or sum(budget_parts) != budget):
                    raise ValueError('catalog_invalid_places')
                if budget is None and any(budget_parts):
                    raise ValueError('catalog_invalid_places')
                totals = dict(budget_total=budget, target_quota=target, special_quota=special,
                              separate_quota=separate, paid_total=paid)
                record = _record(f'{code}:{review_form}:{title}', title, code, review_form, totals)
                _attach_place_groups(record, review, code, review_form, title,
                                     general=general, target=target, special=special, separate=separate, paid=paid)
                records.append(record)
    if not records or [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]:
        raise ValueError('catalog_program_identity_ambiguous')
    return records


PDF_EXTRACTORS['kalmgu-head-plan-2026-v1'] = kalmgu_plan_2026



def ncfu_stavropol_budget_2026(body, review):
    """Read the Stavropol full-time bachelor section of order 868-O."""
    import pdfplumber

    if (review['university_id'], review['year'], review['level'], review['source_namespace']) != (
            'miccedu-266', 2026, 'bachelor', 'stavropol-full-time-budget'):
        raise ValueError('catalog_university_scope_mismatch')
    campus = 'ФГАОУ ВО «Северо-Кавказский федеральный университет» г. Ставрополь'
    header = [
        ['Код направления подготовки', 'Название направления подготовки',
         'Контрольные цифры приема по образовательным программам бакалавриата за счет бюджетных '
         'ассигнований на 2026/27 учебный год (очная форма обучения)', '', '', '', '', ''],
        ['', '', 'Всего', 'из них по очной форме', 'из них:', '', '', ''],
        ['', '', '', '', 'Отдельная квота', 'Особая квота', 'Целевая квота', 'Общий конкурс'],
        list('12345678'), ['Всего:', '', '', '', '', '', '', ''],
        [campus, '', '', '', '', '', '', ''],
    ]
    rows = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 4 or 'от 15.04.2026 г. № 868-О' not in clean(pdf.pages[0].extract_text()):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages[:3]:
            tables = page.extract_tables()
            if len(tables) != 1 or any(len(row) != 8 for row in tables[0]):
                raise ValueError('catalog_source_structure_changed')
            rows.extend([clean(cell or '') for cell in row] for row in tables[0])
    if rows[:len(header)] != header:
        raise ValueError('catalog_source_structure_changed')
    branch_rows = [i for i, row in enumerate(rows) if row[0] == 'Пятигорский институт (филиал) СКФУ']
    if len(branch_rows) != 1:
        raise ValueError('catalog_university_scope_mismatch')

    records = []
    for raw_code, title, total, full_time, separate, special, target, general in rows[len(header):branch_rows[0]]:
        if not raw_code and not any((total, full_time, separate, special, target, general)):
            if title in ('', 'образование'):
                continue
        if raw_code == '44.03.05.' and title.endswith('Начальное образование и дополнительно'):
            # This title and its continuation straddle two pages.
            continue
        if not re.fullmatch(r'\d{2}\.03\.(?!00)\d{2}\.', raw_code) or not title:
            raise ValueError('catalog_source_structure_changed')
        if not all(re.fullmatch(r'[0-9]{1,6}', value) for value in (total, full_time, separate, special, general)):
            raise ValueError('catalog_invalid_places')
        if target not in ('', '-') and not re.fullmatch(r'[0-9]{1,6}', target):
            raise ValueError('catalog_invalid_places')
        code = raw_code.removesuffix('.')
        budget, full_time_budget, separate, special, general = map(int, (total, full_time, separate, special, general))
        target = None if target in ('', '-') else int(target)
        if budget != full_time_budget or budget != general + separate + special + (target or 0):
            raise ValueError('catalog_invalid_places')
        totals = dict(budget_total=budget, target_quota=target, special_quota=special,
                      separate_quota=separate, paid_total=None)
        record = _record(f'{code}:full-time:{title}', title, code, 'full-time', totals)
        _attach_place_groups(record, review, code, 'full-time', title,
                             general=general, target=target, special=special, separate=separate)
        records.append(record)
    if not records or [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]:
        raise ValueError('catalog_program_identity_ambiguous')
    return records


PDF_EXTRACTORS['ncfu-stavropol-budget-2026-v1'] = ncfu_stavropol_budget_2026



def kubstu_head_plan_2026(body, review):
    """Read programme/form totals and verify the published head-campus totals."""
    import pdfplumber

    levels = {'bachelor': '03', 'specialist': '05'}
    if (review['university_id'], review['year']) != ('miccedu-108', 2026) or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    form = review['source_namespace'].removeprefix('head-plan-')
    forms = {'full-time': 0, 'part-time': 6, 'extramural': 12}
    if form not in forms:
        raise ValueError('catalog_university_scope_mismatch')
    rows = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 3 or (
                'ПЛАН ПРИЕМА НА ОБУЧЕНИЕ ПО ПРОГРАММАМ БАКАЛАВРИАТА И СПЕЦИАЛИТЕТА в КубГТУ в 2026 году'
                not in clean(pdf.pages[0].extract_text())):
            raise ValueError('catalog_campaign_mismatch')
        for page in pdf.pages[:2]:
            tables = page.extract_tables()
            if len(tables) != 1 or len(tables[0]) < 6 or any(len(row) != 22 for row in tables[0]):
                raise ValueError('catalog_source_structure_changed')
            table = [[clean(value or '') for value in row] for row in tables[0]]
            for offset, heading, total in ((3, 'Очная форма обучения (ОФО)', 'ИТОГО по ОФО'),
                                           (9, 'Очно-заочная (ОЗФО)', 'ИТОГО по ОЗФО'),
                                           (15, 'Заочная форма обучения (ЗФО)', 'ИТОГО по ЗФО')):
                # These literals include the table engine's order for rotated column labels.
                if (table[0][3] != 'Количество мест' or table[1][offset] != heading or
                        table[2][offset] != 'Бюджет' or table[3][offset] != 'О ГЕ С В' or
                        table[3][offset + 5] != total or
                        table[4][offset + 1:offset + 4] !=
                        ['.л ато ед то в к', 'я аб ато о со в к', '.зи я ав ато л атед ел в ец к']):
                    raise ValueError('catalog_source_structure_changed')
            rows.extend(table[5:])
    cut = [i for i, row in enumerate(rows) if row[0] == 'ИТОГО ПО ГОЛОВНОМУ ВУЗУ:']
    if len(cut) != 1 or rows[cut[0] + 1][0] != 'ФИЛИАЛЫ УНИВЕРСИТЕТА':
        raise ValueError('catalog_university_scope_mismatch')

    records = []
    subtotals = Counter()
    for _, code, title, *places in rows[:cut[0]]:
        if code == 'ИТОГО:':
            continue
        if not re.fullmatch(r'\d{2}\.0[35]\.(?!00)\d{2}', code) or not title:
            raise ValueError('catalog_source_structure_changed')
        if not all(not value or re.fullmatch(r'[0-9]{1,6}', value) for value in places):
            raise ValueError('catalog_invalid_places')
        totals = [int(value) if value else None for value in places]
        for offset in forms.values():
            budget, separate, special, target, paid, total = totals[offset:offset + 6]
            if ((budget or 0) + (paid or 0) != (total or 0) or
                    sum(value or 0 for value in (separate, special, target)) > (budget or 0)):
                raise ValueError('catalog_invalid_places')
        if sum(totals[i] or 0 for i in (5, 11, 17)) != totals[-1]:
            raise ValueError('catalog_invalid_places')
        subtotals.update({i: value for i, value in enumerate(totals) if value is not None})
        if code[3:5] != levels[review['level']] or title.endswith('(для граждан КНР)'):
            continue
        offset = forms[form]
        budget, separate, special, target, paid, total = totals[offset:offset + 6]
        if total is not None:
            admissions = dict(budget_total=budget, target_quota=target, special_quota=special,
                              separate_quota=separate, paid_total=paid)
            records.append(_record(f'{code}:{form}:{title}', title, code, form, admissions))
    if [subtotals[i] for i in range(19)] != [int(value or 0) for value in rows[cut[0]][3:]]:
        raise ValueError('catalog_invalid_places')
    if not records or [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]:
        raise ValueError('catalog_program_identity_ambiguous')
    return records


PDF_EXTRACTORS['kubstu-head-plan-2026-v1'] = kubstu_head_plan_2026



def extract_reviewed(body, review):
    if not review['selection'] or len({s['source_key'] for s in review['selection']}) != len(review['selection']):
        raise ValueError('catalog_incomplete_document')
    if not isinstance(body, bytes) or not 1 <= len(body) <= MAX_SOURCE_BYTES:
        raise ValueError('catalog_invalid_document_size')
    if hashlib.sha256(body).hexdigest() != review['original_sha256']:
        raise ValueError('catalog_original_hash_mismatch')
    content_type = review.get('content_type', 'text/html')
    if content_type == 'application/json':
        try:
            original = json.loads(body.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError('catalog_invalid_document') from error
        extractors = JSON_EXTRACTORS
    else:
        original = BeautifulSoup(decode_html(body), 'html.parser') if content_type == 'text/html' else body
        extractors = {'text/html': EXTRACTORS, 'application/pdf': PDF_EXTRACTORS}.get(content_type, {})
    extractor = extractors.get(review['extractor_version'])
    if not extractor:
        raise ValueError('catalog_unsupported_extractor')
    records = extractor(original, review)
    if records != review['programs']:
        raise ValueError('catalog_review_facts_mismatch')
    if len({p['source_key'] for p in records}) != len(records):
        raise ValueError('catalog_program_identity_ambiguous')
    return records


def load_reviews():
    data = json.loads(REVIEWS.read_text(encoding='utf-8'))
    if data['format'] != 'reviewed-program-catalog-v1' or not data['sources']:
        raise ValueError('catalog_invalid_review_package')
    if (len({r['key'] for r in data['sources']}) != len(data['sources'])
            or len({(r['university_id'], r['year'], r['level'], r['source_namespace']) for r in data['sources']}) != len(data['sources'])):
        raise ValueError('catalog_duplicate_review_scope')
    return data['sources']


def tversu_head_plan_2026(doc, review):
    """Preserve the official competition direction when profiles share all places."""
    if (review['university_id'], review['year']) != ('miccedu-287', 2026):
        raise ValueError('catalog_university_scope_mismatch')
    if not any(clean(link.get_text(' ', strip=True)) == 'Приемная кампания на 2026/2027 учебный год'
               for link in doc.select('a[href]')):
        raise ValueError('catalog_campaign_mismatch')
    heading, segment = {'bachelor': ('Бакалавриат', '03'), 'specialist': ('Специалитет', '05')}[review['level']]
    plan = doc.select_one('#plan_priema')
    if not plan or not any('знак "-" означает, что по данному условию поступления прием не ведется'
                           == clean(note.get_text(' ', strip=True)) for note in plan.select('small')):
        raise ValueError('catalog_source_structure_changed')

    def cells(row):
        return row.find_all(['td', 'th'], recursive=False)

    def label(cell):
        return clean(cell.get_text(' ', strip=True))

    tables = [t for t in plan.select('table[id="priem_kol_mest_table"]')
              if (first := t.select_one('tbody tr')) and label(first) == f'Высшее образование - {heading}']
    if len(tables) != 1:
        raise ValueError('catalog_source_structure_changed')
    headers = [list(map(label, cells(tr))) for tr in tables[0].select('thead tr')]
    if headers != [
            ['№', 'Конкурсная группа', 'Перечень специальностей или направлений подготовки/образовательных программ',
             'Форма обучения', 'Всего', 'Контрольные цифры приема (КЦП)', 'С оплатой обучения'],
            ['Всего по КЦП', 'Основные места', 'Целевая квота', 'Особая квота', 'Отдельная квота']]:
        raise ValueError('catalog_source_structure_changed')

    forms = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}
    review_form = review['source_namespace'].removeprefix('head-plan-')
    records = []
    remaining = None
    for row in tables[0].select('tbody tr')[1:]:
        columns = cells(row)
        spans = [(i, cell.get('rowspan'), cell.get('colspan')) for i, cell in enumerate(columns)
                 if cell.has_attr('rowspan') or cell.has_attr('colspan')]
        if len(columns) != 11 or spans not in ([], [(i, '2', None) for i in (0, 1, 2, 4)]):
            raise ValueError('catalog_source_structure_changed')
        _, direction, profiles, form_name, *_ = map(label, columns)
        match = re.fullmatch(rf'(\d{{2}}\.{segment}\.(?!00)\d{{2}}) (.+)', direction)
        form = forms.get(form_name)
        if not match or not form or not profiles.startswith(match[1] + ' '):
            raise ValueError('catalog_source_structure_changed')
        total, budget, general, target, special, separate, paid = map(_places, columns[4:])
        if not label(columns[4]).isdecimal() or budget != general + target + special + separate:
            raise ValueError('catalog_invalid_places')
        if remaining is not None:
            if spans or (direction, profiles, total - budget - paid) != remaining:
                raise ValueError('catalog_invalid_places')
            remaining = None
        elif spans:
            remaining = (direction, profiles, budget + paid)
        elif total != budget + paid:
            raise ValueError('catalog_invalid_places')
        if form != review_form:
            continue
        code, direction_title = match.groups()
        # The source ties all places to the direction/form competition, even for multiple profiles.
        key = f'{code}:{form}'
        totals = dict(budget_total=budget, target_quota=target, special_quota=special,
                      separate_quota=separate, paid_total=paid)
        record = _record(key, direction_title, code, form, totals)
        _attach_place_groups(record, review, code, form, direction_title,
                             general=general, target=target, special=special, separate=separate, paid=paid)
        records.append(record)

    if remaining is not None or not records or (
            [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]):
        raise ValueError('catalog_program_identity_ambiguous')
    return records


def kalmgu_plan_2026(body, review):
    """Extract the main table linked under Kalmyk State's 2026/27 rules."""
    import pdfplumber

    levels = {'bachelor': ('03', 'бакалавр'), 'specialist': ('05', 'специалитет')}
    if (review['university_id'], review['year']) != ('miccedu-92', 2026) or review['level'] not in levels:
        raise ValueError('catalog_university_scope_mismatch')
    segment, qualification = levels[review['level']]
    forms = {'очная': 'full-time', 'заочная': 'extramural', 'очно-заочная': 'part-time'}
    review_form = review['source_namespace'].removeprefix('head-plan-')
    records = []
    with pdfplumber.open(BytesIO(body)) as pdf:
        if len(pdf.pages) != 10 or (
                'Перечень конкурсов, условий поступления и формы обучения Бакалавриат/Специалитет'
                not in clean(pdf.pages[0].extract_text())) or (
                'образовательная программа, реализуемая на английском языке'
                not in clean(pdf.pages[-1].extract_text())):
            raise ValueError('catalog_source_structure_changed')
        for index, page in enumerate(pdf.pages[:-1]):
            tables = page.extract_tables()
            if len(tables) != 1:
                raise ValueError('catalog_source_structure_changed')
            table = tables[0]
            width = 14 if index == 0 else 13
            if len(table) < 3 or any(len(row) != width for row in table):
                raise ValueError('catalog_source_structure_changed')
            # The first page has extra vertical edges within the direction cell.
            if index == 0:
                table = [row[:2] + row[4:11] + [None] + row[11:] for row in table]
            header = [re.sub(r'\s+', '', value or '') for value in table[0]]
            quotas = [re.sub(r'\s+', '', value or '') for value in table[1]]
            if header != ['Коднаправления', 'Направлениеподготовки', 'Направленность,профиль', 'Квалификация',
                          'Формаобучения', 'КЦП', 'Квота', '', '', '', 'Заказчикицелевогообучения',
                          'Основныебюдж.места', 'Местаподоговорамобоказанииплатныхобраз.услуг'] or quotas[6:9] != [
                              'отдельная', 'особая', 'целеваядетализированная']:
                raise ValueError('catalog_source_structure_changed')
            previous = None
            for row in table[2:]:
                code, _, title, degree, form_label, budget, separate, special, target, _, _, general, paid = (
                    clean(value or '') for value in row)
                if not code and not form_label:
                    if any((budget, separate, special, target, general, paid)):
                        raise ValueError('catalog_source_structure_changed')
                    continue
                if code:
                    previous = code, title, degree.replace(' ', '')
                if previous is None or form_label not in forms:
                    raise ValueError('catalog_source_structure_changed')
                code, title, degree = previous
                if code == '35.03.07':
                    # The profile is split across pages.
                    continue
                if degree != qualification or forms[form_label] != review_form:
                    continue
                if not re.fullmatch(rf'\d{{2}}\.{segment}\.(?!00)\d{{2}}', code) or not title:
                    raise ValueError('catalog_source_structure_changed')
                values = (budget, separate, special, target, general, paid)
                if not all(re.fullmatch(r'[0-9]{1,6}|-', value) for value in values):
                    raise ValueError('catalog_invalid_places')
                budget, separate, special, target, general, paid = [
                    None if value == '-' else int(value) for value in values]
                budget_parts = (separate, special, target, general)
                if budget is not None and (None in budget_parts or sum(budget_parts) != budget):
                    raise ValueError('catalog_invalid_places')
                if budget is None and any(budget_parts):
                    raise ValueError('catalog_invalid_places')
                totals = dict(budget_total=budget, target_quota=target, special_quota=special,
                              separate_quota=separate, paid_total=paid)
                record = _record(f'{code}:{review_form}:{title}', title, code, review_form, totals)
                _attach_place_groups(record, review, code, review_form, title,
                                     general=general, target=target, special=special, separate=separate, paid=paid)
                records.append(record)
    if not records or [r['source_key'] for r in records] != [s['source_key'] for s in review['selection']]:
        raise ValueError('catalog_program_identity_ambiguous')
    return records


EXTRACTORS['tversu-head-plan-2026-v1'] = tversu_head_plan_2026


PDF_EXTRACTORS['kalmgu-head-plan-2026-v1'] = kalmgu_plan_2026
