"""One bounded HTML-table decoder driven by reviewed source profiles."""
from dataclasses import dataclass
from decimal import Decimal,InvalidOperation
import hashlib
import re
from urllib.parse import urlsplit
from .contracts import AdapterError,CandidateRow,ParsedList,scoped_candidate_key
from .html_inspection import document
from .registry import Adapter,Attestation

VERSION='reviewed-html-table-v1'
SCHEMA_SET_VERSION='reviewed-html-table-v2'
SECTION_VERSION='reviewed-section-table-v1'
DETAILS_VERSION='reviewed-details-table-v1'
SECTION_VERSIONS=(SECTION_VERSION, DETAILS_VERSION)
FILTERED_VERSION='reviewed-filtered-table-v1'


def clean(value):return ' '.join(value.replace(r'\xa0',' ').split())


@dataclass(frozen=True)
class TableProfile:
    source_id:str
    group_id:str
    url:str
    year:int
    rows:int
    seats:int
    table_selector:str
    row_selector:str
    columns:tuple[tuple[str,int|str],...]
    cell_count:int
    headers:tuple[str,...]
    identity:tuple[tuple[str,str],...]
    proof:Attestation|None=None
    cell_labels:tuple[str,...]=()
    priority_pattern:str=r'([0-9]{1,4})'
    public_code_enrolled_suffix:bool=False
    kind:str='archive'
    season_pattern:str=r'Приемная кампания\s+([0-9]{4})'
    catalog:tuple[tuple[str,str],...]=()
    version:str=VERSION
    unordered_label_groups:tuple[tuple[str,...],...]=()
    season_selector:str|None=None
    section_selector:str|None=None
    section_index:int|None=None
    section_count:int|None=None
    section_metadata:str|None=None
    zero_priority_unknown:bool=False
    header_spans:tuple[tuple[int,int],...]=()
    cell_classes:tuple[str,...]=()
    cell_identity:tuple[tuple[int,str],...]=()
    code_selector:str|None=None
    public_code_pattern:str|None=None
    enrolled_selector:str|None=None
    enrolled_pattern:str|None=None
    declared_count:tuple[str,str]|None=None
    lookup_code_hint:str|None=None

    def __post_init__(self):
        from .fetcher import valid_domains
        url=urlsplit(self.url)
        valid=(url.scheme=='https' and not url.username and not url.password and not url.fragment and url.port in (None,443)
            and valid_domains(frozenset({url.hostname})) and self.kind in ('archive','live') and type(self.year) is int and 2000<=self.year<=2100
            and type(self.rows) is int and 1<=self.rows<=100_000 and type(self.seats) is int and 0<=self.seats<=1_000_000
            and type(self.cell_count) is int and 1<=self.cell_count<=100
            and isinstance(self.headers,tuple) and bool(self.headers) and isinstance(self.identity,tuple) and bool(self.identity)
            and len({name for name,_ in self.columns})==len(self.columns) and {'rank','code','score'}<={name for name,_ in self.columns}
            and all(name in ('rank','code','score','consent','priority','status') and ((type(column) is int and 0<=column<self.cell_count) or (isinstance(column,str) and column in self.cell_labels)) for name,column in self.columns))
        if (not valid or self.version not in (VERSION,SCHEMA_SET_VERSION,*SECTION_VERSIONS,FILTERED_VERSION)
            or self.version==VERSION and self.unordered_label_groups
            or any(len(group)<2 or len(set(group))!=len(group) or any(not isinstance(x,str) or not x for x in group) for group in self.unordered_label_groups)):
            raise ValueError('invalid_table_profile')
        if self.version in SECTION_VERSIONS:
            if (self.version==SECTION_VERSION and (not isinstance(self.season_selector,str) or not self.season_selector)
                or self.version==DETAILS_VERSION and (self.kind!='archive' or self.season_selector is not None)
                or not isinstance(self.section_selector,str)
                or not self.section_selector or type(self.section_index) is not int or type(self.section_count) is not int
                or not 0<=self.section_index<self.section_count<=100 or not isinstance(self.section_metadata,str) or not self.section_metadata
                or type(self.zero_priority_unknown) is not bool or len(self.header_spans)!=len(self.headers)
                or any(len(pair)!=2 or any(type(n) is not int or not 1<=n<=100 for n in pair) for pair in self.header_spans)):
                raise ValueError('invalid_section_profile')
        elif self.version==FILTERED_VERSION:
            if (any(v is not None for v in (self.section_selector,self.section_index,self.section_count,self.section_metadata))
                or self.zero_priority_unknown or self.public_code_enrolled_suffix or not isinstance(self.season_selector,str) or not self.season_selector
                or len(self.header_spans)!=len(self.headers) or any(len(pair)!=2 or any(type(n) is not int or not 1<=n<=100 for n in pair) for pair in self.header_spans)
                or not isinstance(self.cell_classes,tuple) or not isinstance(self.cell_identity,tuple)
                or len(self.cell_classes)!=self.cell_count or any(not isinstance(c,str) for c in self.cell_classes)
                or any(len(pair)!=2 or type(pair[0]) is not int or not 0<=pair[0]<self.cell_count or not isinstance(pair[1],str) for pair in self.cell_identity)
                or any(not isinstance(s,str) or not s for s in (self.code_selector,self.public_code_pattern,self.enrolled_selector,self.enrolled_pattern,self.lookup_code_hint))
                or len(self.lookup_code_hint)>300 or any(ord(c)<32 or ord(c)==127 for c in self.lookup_code_hint)
                or not isinstance(self.declared_count,tuple) or len(self.declared_count)!=2
                or any(not isinstance(s,str) or not s for s in self.declared_count)
                or re.compile(self.public_code_pattern).groups!=1 or re.compile(self.declared_count[1]).groups!=1):
                raise ValueError('invalid_filtered_profile')
            re.compile(self.enrolled_pattern)
        elif any(v is not None for v in (self.season_selector,self.section_selector,self.section_index,self.section_count,self.section_metadata)) or self.zero_priority_unknown or self.header_spans:
            raise ValueError('section_options_require_new_version')
        if self.version!=FILTERED_VERSION and (self.cell_classes or self.cell_identity or any(v is not None for v in (self.code_selector,self.public_code_pattern,self.enrolled_selector,self.enrolled_pattern,self.declared_count,self.lookup_code_hint))):
            raise ValueError('filtered_options_require_new_version')
        re.compile(self.season_pattern);re.compile(self.priority_pattern)

    def binding_matches(self,binding):
        return (binding.source_id,binding.group_id,binding.url,binding.domain,binding.year,binding.kind,binding.adapter_version)==(
            self.source_id,self.group_id,self.url,urlsplit(self.url).hostname,self.year,self.kind,self.version)


def schema_label(value,profile):
    if profile.version==VERSION:return value
    prefix=re.match(r'^(Экз\.\s+[0-9]+\s+)(.*)$',value)
    content=prefix[2] if prefix else value
    parts=tuple(part.strip() for part in content.split('/'))
    for group in profile.unordered_label_groups:
        if len(parts)==len(group) and set(parts)==set(group):
            return (prefix[1] if prefix else '')+' / '.join(sorted(group))
    return value


def section_metadata(node):
    return re.sub(r'^(?:Показать|Скрыть)\s*','',clean(node.get_text(' ',strip=True)))


def parse_table(response,binding,secret,profile):
    if not profile.binding_matches(binding) or response.url!=profile.url:raise AdapterError('invalid_binding')
    if not binding.enabled:raise AdapterError('source_disabled')
    try:
        if response.content_type!='text/html' or (response.charset or 'utf-8').lower() not in ('utf-8','utf8') or hashlib.sha256(response.body).hexdigest()!=response.payload_hash or not response.body.rstrip().endswith(b'</html>'):raise ValueError()
        soup=document(response.body)
        if soup.select('.pagination,.pager,a[rel="next"]'):raise ValueError()
        if profile.version==DETAILS_VERSION:
            # The campaign is attested through the dated archive index. A child
            # page with different bytes requires another independent review.
            if profile.proof is None or response.payload_hash!=profile.proof.original_sha256:raise ValueError()
        else:
            season_texts=(node.get_text(' ',strip=True) for node in soup.select(profile.season_selector)) if profile.season_selector else soup.find_all(string=True)
            seasons={int(match[1]) for text in season_texts if (match:=re.search(profile.season_pattern,text.strip()))}
            if seasons!={profile.year}:raise ValueError()
        if profile.declared_count:
            nodes=soup.select(profile.declared_count[0])
            if len(nodes)!=1 or nodes[0].find('table') is not None:raise ValueError()
            match=re.fullmatch(profile.declared_count[1],clean(nodes[0].get_text(' ',strip=True)))
            if match is None or int(match[1])!=profile.rows:raise ValueError()
        identity={}
        for selector,expected in profile.identity:identity.setdefault(selector,[]).append(expected)
        for selector,expected in identity.items():
            if sorted(clean(node.get_text(' ',strip=True)) for node in soup.select(selector))!=sorted(expected):raise ValueError()
        context=soup
        if profile.version in SECTION_VERSIONS:
            sections=soup.select(profile.section_selector)
            if len(sections)!=profile.section_count:raise ValueError()
            context=sections[profile.section_index]
            if profile.version==DETAILS_VERSION:
                previous=context.find_previous_sibling('strong') if context.name=='details' else None
            else:
                previous=context.find_previous_sibling('tr')
                if previous is not None and 'tr-accordion' not in previous.get('class',[]):raise ValueError()
            if previous is None or section_metadata(previous)!=profile.section_metadata:raise ValueError()
        tables=context.select(profile.table_selector)
        if len(tables)!=1:raise ValueError()
        table=tables[0];headers=tuple(clean(h.get_text(' ',strip=True)) for h in table.select('th'))
        if tuple(schema_label(h,profile) for h in headers)!=tuple(schema_label(h,profile) for h in profile.headers):raise ValueError()
        if profile.header_spans and tuple((int(h.get('rowspan',1)),int(h.get('colspan',1))) for h in table.select('th'))!=profile.header_spans:raise ValueError()
        rows=[row for row in table.select(profile.row_selector) if row.find_all('td',recursive=False)]
        if len(rows)!=profile.rows:raise ValueError()
        entries=[];seen=set()
        for index,row in enumerate(rows,1):
            cells=row.find_all('td',recursive=False)
            if len(cells)!=profile.cell_count:raise ValueError()
            if profile.cell_classes and tuple(' '.join(td.get('class',[])) for td in cells)!=profile.cell_classes:raise ValueError()
            if any(clean(cells[column].get_text(' ',strip=True))!=expected for column,expected in profile.cell_identity):raise ValueError()
            labels=[td.get('data-label') for td in cells]
            if profile.cell_labels and tuple(schema_label(label,profile) for label in labels)!=tuple(schema_label(label,profile) for label in profile.cell_labels):raise ValueError()
            by_label={td.get('data-label'):td for td in cells}
            fields={name:clean((cells[column] if isinstance(column,int) else by_label[column]).get_text(' ',strip=True)) for name,column in profile.columns}
            if fields['rank']!=str(index):raise ValueError()
            code=fields['code'];enrolled=False
            if profile.version==FILTERED_VERSION:
                column=dict(profile.columns)['code'];cell=cells[column] if isinstance(column,int) else by_label[column]
                nodes=cell.select(profile.code_selector)
                if len(nodes)!=1:raise ValueError()
                match=re.fullmatch(profile.public_code_pattern,clean(nodes[0].get_text(' ',strip=True)))
                if match is None:raise ValueError()
                code=match[1]  # Reviewed minimal identifier; discard other public-code components.
                markers=cell.select(profile.enrolled_selector)
                if len(markers)>1 or any(re.fullmatch(profile.enrolled_pattern,clean(n.get_text(' ',strip=True))) is None for n in markers):raise ValueError()
                enrolled=bool(markers)
            if profile.public_code_enrolled_suffix:
                match=re.fullmatch(r'([A-Za-z0-9-]{1,64})(?:\s*\((Зачислен)\))?',code)
                if match is None:raise ValueError()
                code=match[1];enrolled=bool(match[2])
            if not re.fullmatch(r'[A-Za-z0-9-]{1,64}',code):raise ValueError()
            key=scoped_candidate_key(binding,code,secret)
            if key in seen:raise ValueError()
            seen.add(key)
            score_text=fields['score'];score=None
            if score_text not in ('','-','---'):
                if not re.fullmatch(r'[0-9]{1,4}(?:[.,][0-9]{1,2})?',score_text):raise ValueError()
                score=Decimal(score_text.replace(',','.'))
            consent=fields.get('consent')
            if consent not in (None,'Да','Нет','---',''):raise ValueError()
            priority_text=fields.get('priority');priority=None
            if priority_text not in (None,'','---','-'):
                match=re.fullmatch(profile.priority_pattern,priority_text)
                if match is None:raise ValueError()
                priority=int(match[1])
                if priority==0 and profile.zero_priority_unknown:priority=None
            status=fields.get('status')
            if status not in (None,'','---','Зачислен'):raise ValueError()
            enrolled=enrolled or status=='Зачислен'
            entries.append(CandidateRow(candidate_key=key,row_ref=f'row/{index}',official_rank=index,score=score,consent={'Да':True,'Нет':False}.get(consent),priority=priority,participation='enrolled' if enrolled else 'unknown'))
        warnings=['no_source_timestamp']
        if any(row.consent is None for row in entries):warnings.append('unknown_consent')
        if any(row.priority is None for row in entries):warnings.append('unknown_priority')
        return ParsedList(source_id=binding.source_id,group_id=binding.group_id,year=profile.year,adapter_version=profile.version,kind=profile.kind,complete=True,expected_rows=profile.rows,seats=profile.seats,source_updated_at=None,entries=tuple(entries),warnings=tuple(warnings))
    except AdapterError:raise
    except (ValueError,TypeError,KeyError,IndexError,InvalidOperation):raise AdapterError('invalid_format') from None


def make_table_adapter(secret,profiles,*,version=VERSION):
    if not isinstance(secret,bytes) or len(secret)<32:raise ValueError('source_identity_key_required')
    profiles=tuple(profiles)
    if not profiles or any(p.proof is None or p.version!=version for p in profiles):raise ValueError('reviewed_profiles_required')
    if version not in SECTION_VERSIONS and len({p.url for p in profiles})!=len(profiles):raise ValueError('reviewed_profiles_required')
    by_url={profile.url:profile for profile in profiles}
    by_scope={(p.source_id,p.group_id,p.url,p.year,p.kind):p for p in profiles}
    if len(by_scope)!=len(profiles):raise ValueError('duplicate_reviewed_scope')
    if version==SECTION_VERSION:
        for url in by_url:
            sections=[p for p in profiles if p.url==url]
            if (len({p.section_count for p in sections})!=1
                or sorted(p.section_index for p in sections)!=list(range(sections[0].section_count))
                or sum(p.rows for p in sections)!=sections[0].proof.sample_rows):
                raise ValueError('incomplete_page_attestation')
    if version==DETAILS_VERSION:
        for url in by_url:
            sections=[p for p in profiles if p.url==url]
            if (len({p.section_count for p in sections})!=1
                or len({p.section_index for p in sections})!=len(sections)
                or sum(p.rows for p in sections)!=sections[0].proof.sample_rows):
                raise ValueError('incomplete_page_attestation')
    proofs={}
    for p in profiles:
        key=(p.url,p.year,p.kind)
        if key in proofs and proofs[key]!=p.proof:raise ValueError('conflicting_page_attestation')
        proofs[key]=p.proof
    def decode(response,binding):
        profile=by_scope.get((binding.source_id,binding.group_id,binding.url,binding.year,binding.kind)) if version in SECTION_VERSIONS else by_url.get(binding.url)
        if profile is None:raise AdapterError('invalid_binding')
        return parse_table(response,binding,secret,profile)
    return Adapter(version,frozenset(urlsplit(p.url).hostname for p in profiles),decode,attested=True,attestations=tuple(proofs.values()),max_bytes=8*1024*1024)
