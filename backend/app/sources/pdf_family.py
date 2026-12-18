"""Bounded PDF competition-list decoder driven by reviewed source profiles."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import io
import re
from urllib.parse import urlsplit

from .contracts import AdapterError, CandidateRow, ParsedList, scoped_candidate_key
from .registry import Adapter, Attestation

VERSION = 'reviewed-pdf-list-v1'

ROLE_NAMES = ('rank', 'code', 'score', 'consent', 'priority')
REQUIRED_ROLES = frozenset(ROLE_NAMES)

HEAD_RANK = '№'
HEAD_CODE = 'Уникальный код, присвоенный поступающему'
HEAD_MAIN_PRIORITY = 'Основной высший приоритет'
HEAD_OTHER_PRIORITY = 'Основной высший приоритет в другом конкурсе'
HEAD_SCORE = 'Сумма баллов (ВИ и ИД)'
HEAD_SUM_VI = 'Сумма баллов за ВИ'
HEAD_EXAMS = 'Количество баллов'
HEAD_ID = 'Баллы ИД'
HEAD_PP = 'ПП*'
HEAD_GPA = 'Ср. балл документа об образовании'
HEAD_CONSENT = 'Наличие согласия'
HEAD_PRIORITY = 'Приоритет зачисления'
HEAD_PASS = 'Высший проходной приоритет с учетом согласия'
HEAD_PASS_OTHER = 'Высший проходной приоритет в другом конкурсе'

SCORE_PATTERN = re.compile(r'[0-9]{1,4}(?:[.,][0-9]{1,2})?')


def clean(value):
    return ' '.join((value or '').replace(r'\xa0', ' ').split())


def header_key(value):
    # PDF headers wrap words with spaces and hyphenate some syllables.
    return re.sub(r'\s+', '', re.sub(r'-\s+', '', clean(value)))


@dataclass(frozen=True)
class PdfProfile:
    source_id: str
    group_id: str
    url: str
    year: int
    rows: int
    seats: int
    page_number: int
    section_title: str
    study_form: str
    funding_line: str
    columns: tuple[tuple[str, int], ...]
    proof: Attestation | None = None
    kind: str = 'archive'
    extra_priority: bool = False
    code_pattern: str = r'[0-9]{7}'
    catalog: tuple[tuple[str, str], ...] = ()
    version: str = VERSION
    source_updated_at: datetime | None = None
    seats_line_prefix: str = 'Количество мест:'

    def __post_init__(self):
        from .fetcher import valid_domains
        url = urlsplit(self.url)

        def bounded_text(value, maximum):
            return (isinstance(value, str) and 1 <= len(value) <= maximum
                    and clean(value) == value
                    and not any(ord(char) < 32 or ord(char) == 127 for char in value))

        valid = (url.scheme == 'https' and not url.username and not url.password
                 and not url.fragment and url.port in (None, 443)
                 and valid_domains(frozenset({url.hostname}))
                 and self.kind in ('archive', 'live')
                 and type(self.year) is int and 2000 <= self.year <= 2100
                 and type(self.rows) is int and 1 <= self.rows <= 100_000
                 and type(self.seats) is int and 0 <= self.seats <= 1_000_000
                 and type(self.page_number) is int and 1 <= self.page_number <= 100_000
                 and bounded_text(self.section_title, 300)
                 and bounded_text(self.study_form, 300)
                 and bounded_text(self.funding_line, 500)
                 and bounded_text(self.seats_line_prefix, 100)
                 and isinstance(self.columns, tuple) and bool(self.columns)
                 and all(isinstance(pair, tuple) and len(pair) == 2
                         and pair[0] in ROLE_NAMES and type(pair[1]) is int and 0 <= pair[1] <= 99
                         for pair in self.columns)
                 and len({name for name, _ in self.columns}) == len(self.columns)
                 and REQUIRED_ROLES <= {name for name, _ in self.columns}
                 and isinstance(self.catalog, tuple)
                 and all(isinstance(pair, tuple) and len(pair) == 2
                         and all(isinstance(part, str) for part in pair) for pair in self.catalog)
                 and type(self.extra_priority) is bool
                 and isinstance(self.code_pattern, str) and bool(self.code_pattern)
                 and (self.proof is None or isinstance(self.proof, Attestation))
                 and self.version == VERSION
                 and (self.source_updated_at is None
                      or (isinstance(self.source_updated_at, datetime)
                          and self.source_updated_at.utcoffset() is not None)))
        if not valid:
            raise ValueError('invalid_pdf_profile')
        try:
            pattern = re.compile(self.code_pattern)
            if pattern.groups != 0 or pattern.fullmatch('') is not None:
                raise ValueError()
        except (re.error, ValueError):
            raise ValueError('invalid_pdf_profile') from None
        if len(self.category_columns()) != len(ROLE_NAMES):
            raise ValueError('invalid_pdf_profile')

    def category_columns(self):
        return dict(self.columns)

    def binding_matches(self, binding):
        return (binding.source_id, binding.group_id, binding.url, binding.domain, binding.year, binding.kind,
                binding.adapter_version) == (
            self.source_id, self.group_id, self.url, urlsplit(self.url).hostname, self.year, self.kind, self.version)


def decimal_cell(value):
    if not SCORE_PATTERN.fullmatch(value):
        raise ValueError('invalid score')
    return Decimal(value.replace(',', '.'))


def parse_pdf(response, binding, secret, profile):
    if not profile.binding_matches(binding) or response.url != profile.url:
        raise AdapterError('invalid_binding')
    if not binding.enabled:
        raise AdapterError('source_disabled')
    try:
        if (response.content_type != 'application/pdf'
                or hashlib.sha256(response.body).hexdigest() != response.payload_hash
                or profile.proof is None
                or response.payload_hash not in (profile.proof.fixture_sha256, profile.proof.original_sha256)):
            raise ValueError()
        import pdfplumber
        with pdfplumber.open(io.BytesIO(response.body)) as pdf:
            if profile.page_number > len(pdf.pages):
                raise ValueError()
            page = pdf.pages[profile.page_number - 1]
            lines = [clean(line) for line in (page.extract_text() or '').splitlines()]
            lines = [line for line in lines if line]
            expected_head = [profile.section_title, profile.study_form, profile.funding_line,
                             f'{profile.seats_line_prefix} {profile.seats}']
            if lines[:4] != expected_head:
                raise ValueError()
            tables = page.find_tables()
            if len(tables) != 1:
                raise ValueError()
            rows = tables[0].extract()
        if len(rows) != profile.rows + 2 or not rows:
            raise ValueError()
        width = len(rows[0])
        if width < 18 or any(len(row) != width for row in rows):
            raise ValueError()
        header, second = rows[0], rows[1]

        extra = header_key(header[-1]) == header_key(HEAD_PASS_OTHER)
        if extra != profile.extra_priority:
            raise ValueError()
        id_index = width - (7 if extra else 6)
        if id_index < 12 or (id_index - 6) % 2:
            raise ValueError()
        expected = {
            0: HEAD_RANK, 1: HEAD_CODE, 2: HEAD_MAIN_PRIORITY, 3: HEAD_OTHER_PRIORITY,
            4: HEAD_SCORE, 5: HEAD_SUM_VI, 6: HEAD_EXAMS,
            id_index: HEAD_ID, id_index + 1: HEAD_PP, id_index + 2: HEAD_GPA,
            id_index + 3: HEAD_CONSENT, id_index + 4: HEAD_PRIORITY, id_index + 5: HEAD_PASS,
        }
        if extra:
            expected[id_index + 6] = HEAD_PASS_OTHER
        if any(header_key(header[index]) != header_key(label) for index, label in expected.items()):
            raise ValueError()
        if any(header_key(header[index]) for index in range(7, id_index)):
            raise ValueError()
        if (header_key(header[id_index + 1]) != header_key(HEAD_PP)
                or header_key(header[id_index + 2]) != header_key(HEAD_GPA)):
            raise ValueError()
        declared = dict(profile.columns)
        if declared != {'rank': 0, 'code': 1, 'score': 4,
                        'consent': id_index + 3, 'priority': id_index + 4}:
            raise ValueError()

        exam_cells = id_index - 6
        for offset in range(0, exam_cells, 2):
            label, blank = clean(second[6 + offset]), clean(second[6 + offset + 1])
            if not label or len(label) > 100 or blank:
                raise ValueError()
        if any(clean(second[index]) for index in range(id_index, width)):
            raise ValueError()

        entries = []
        seen = set()
        for rank, row in enumerate(rows[2:], 1):
            values = [clean(value) for value in row]
            if values[0] != str(rank):
                raise ValueError()
            if values[2] not in ('', 'Да') or values[3] not in ('', 'Да'):
                raise ValueError()
            code = values[1]
            if re.fullmatch(profile.code_pattern, code) is None:
                raise ValueError()
            key = scoped_candidate_key(binding, code, secret)
            if key in seen:
                raise ValueError()
            seen.add(key)
            for offset in range(0, exam_cells, 2):
                if not values[6 + offset]:
                    raise ValueError()
                decimal_cell(values[6 + offset + 1])
            score = decimal_cell(values[4])
            sum_vi = decimal_cell(values[5])
            id_text = values[id_index]
            if id_text and re.fullmatch(r'[0-9]{1,3}', id_text) is None:
                raise ValueError()
            id_points = Decimal(id_text) if id_text else Decimal(0)
            if sum_vi + id_points != score:
                raise ValueError()
            if values[id_index + 1] not in ('', 'Нет', 'Да'):
                raise ValueError()
            if values[id_index + 2] and SCORE_PATTERN.fullmatch(values[id_index + 2]) is None:
                raise ValueError()
            consent_text = values[id_index + 3]
            if consent_text not in ('', 'Бумажное', 'Электронное'):
                raise ValueError()
            consent = True if consent_text else None
            priority_text = values[id_index + 4]
            priority = None
            if priority_text:
                if re.fullmatch(r'[0-9]{1,4}', priority_text) is None:
                    raise ValueError()
                priority = int(priority_text)
                if not 1 <= priority <= 1000:
                    raise ValueError()
            pass_columns = [id_index + 5] + ([id_index + 6] if extra else [])
            for column in pass_columns:
                if values[column] and re.fullmatch(r'Да \([0-9]{1,4}\)', values[column]) is None:
                    raise ValueError()
            entries.append(CandidateRow(candidate_key=key, row_ref=f'row/{rank}', official_rank=rank,
                                        score=score, consent=consent, priority=priority, participation='unknown'))
        warnings = []
        if profile.source_updated_at is None:
            warnings.append('no_source_timestamp')
        if any(row.consent is None for row in entries):
            warnings.append('unknown_consent')
        if any(row.priority is None for row in entries):
            warnings.append('unknown_priority')
        return ParsedList(source_id=binding.source_id, group_id=binding.group_id, year=profile.year,
                          adapter_version=profile.version, kind=profile.kind, complete=True,
                          expected_rows=profile.rows, seats=profile.seats,
                          source_updated_at=profile.source_updated_at, entries=tuple(entries),
                          warnings=tuple(warnings))
    except AdapterError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, InvalidOperation, OSError):
        raise AdapterError('invalid_format') from None
    except Exception:
        raise AdapterError('invalid_format') from None


def make_pdf_adapter(secret, profiles, *, version=VERSION):
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError('source_identity_key_required')
    profiles = tuple(profiles)
    if not profiles or any(p.proof is None or p.version != version for p in profiles):
        raise ValueError('reviewed_profiles_required')
    by_scope = {}
    for p in profiles:
        key = (p.source_id, p.group_id, p.url, p.year, p.kind)
        if key in by_scope:
            raise ValueError('duplicate_reviewed_scope')
        by_scope[key] = p
    if len({(p.url, p.page_number) for p in profiles}) != len(profiles):
        raise ValueError('duplicate_reviewed_scope')
    by_url = {}
    for p in profiles:
        by_url.setdefault(p.url, []).append(p)
    proofs = {}
    for url, sections in by_url.items():
        proof = sections[0].proof
        if any(p.proof != proof for p in sections):
            raise ValueError('conflicting_page_attestation')
        if any((p.year, p.kind) != (proof.year, proof.kind) for p in sections):
            raise ValueError('conflicting_page_attestation')
        if sum(p.rows for p in sections) != proof.sample_rows:
            raise ValueError('incomplete_page_attestation')
        proofs[(url, sections[0].year, sections[0].kind)] = proof

    def decode(response, binding):
        profile = by_scope.get((binding.source_id, binding.group_id, binding.url, binding.year, binding.kind))
        if profile is None:
            raise AdapterError('invalid_binding')
        return parse_pdf(response, binding, secret, profile)

    return Adapter(version, frozenset(urlsplit(p.url).hostname for p in profiles), decode,
                   attested=True, attestations=tuple(proofs.values()), max_bytes=8 * 1024 * 1024)
