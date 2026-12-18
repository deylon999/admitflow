"""Verify the two official documents for the same Conservatory competition sections."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import re

import pdfplumber
import pypdfium2 as pdfium


SOURCES = (
    ('2026-07-27', '8a36e24c5ad4547e7b94261b81235b54b0dc7bbf6f83e653a46686e08b384967',
     55, 'https://www.mosconsv.ru/upload/images/Documents/Priem/2026/spiski_2707.pdf', (27, 28)),
    ('2026-07-28', '0f822f7b8a0afeeea0d0b0f045d962407c18984d48d052fbbd1e6a0e771a5715',
     53, 'https://www.mosconsv.ru/upload/images/Documents/Priem/2026/Spiski_2807.pdf', (26, 27)),
)
SECTIONS = (('Композиция', 5), ('Композиция (2 высшее бюджет)', 1))


def require(condition, label):
    if not condition:
        raise ValueError(label)


def normalized(text):
    return ' '.join(text.lower().split())


def verify(path, receipt):
    date, expected_hash, pages, url, section_pages = receipt
    require(sha256(path.read_bytes()).hexdigest() == expected_hash, f'{date}: SHA-256 mismatch')
    sections = []
    with pdfplumber.open(path) as document, pdfium.PdfDocument(path) as second:
        require(len(document.pages) == len(second) == pages, f'{date}: page count mismatch')
        for page_number, (label, seats) in zip(section_pages, SECTIONS, strict=True):
            page = document.pages[page_number - 1]
            with closing(second[page_number - 1]) as alternate, closing(alternate.get_textpage()) as text:
                for extracted in (page.extract_text(), text.get_text_bounded()):
                    value = normalized(extracted or '')
                    identity = normalized(f'53.05.06 Композиция {label}')
                    require(identity in value and value.split('очная форма', 1)[0].rstrip().endswith(identity),
                            f'{date} page {page_number}: section identity mismatch')
                    require('за счёт бюджетных ассигнований' in value.replace('счет', 'счёт')
                            and 'основные места' in value,
                            f'{date} page {page_number}: funding mismatch')
                    require(re.findall(r'количество мест\s*:\s*(\d+)\b', value) == [str(seats)],
                            f'{date} page {page_number}: seat mismatch')
                table, = page.find_tables()
                ranks = []
                for row, cells in zip(table.rows, table.extract(), strict=True):
                    rank = (cells[0] or '').strip()
                    if not re.fullmatch(r'\d+', rank):
                        continue
                    left, top, right, bottom = row.cells[0]
                    independent = text.get_text_bounded(left, page.height - top, right, page.height - bottom)
                    require(independent.strip() == rank, f'{date} page {page_number}: rank mismatch')
                    ranks.append(int(rank))
                require(ranks and ranks == list(range(1, len(ranks) + 1)),
                        f'{date} page {page_number}: nonconsecutive ranks')
                sections.append(dict(page=page_number, title=label, seats=seats, rows=len(ranks)))
    return dict(date=date, url=url, sha256=expected_hash, sections=sections)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('july27', type=Path)
    parser.add_argument('july28', type=Path)
    args = parser.parse_args()
    results = [verify(path, receipt) for path, receipt in zip((args.july27, args.july28), SOURCES, strict=True)]
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
