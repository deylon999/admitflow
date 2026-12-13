import importlib.util
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('admissions_inventory',Path(__file__).resolve().parents[2]/'scripts/data/admissions_inventory.py')
inventory=importlib.util.module_from_spec(spec);spec.loader.exec_module(inventory)


def test_candidate_selection_prefers_lists_and_excludes_hr_and_news():
    row={'links':[{'url':'https://example.edu/news/contest','label':'Конкурс поступающих'},
                  {'url':'https://example.edu/jobs','label':'Приём на работу'},
                  {'url':'https://trudvsem.ru/ratings_education','label':'Национальный рейтинг трудоустройства'},
                  {'url':'https://example.edu/priem','label':'Поступающим'},
                  {'url':'https://example.edu/rating','label':'Конкурсные списки'}]}
    assert inventory.choose_links(row)==['https://example.edu/rating','https://example.edu/priem']


def test_structure_never_exports_candidate_values_or_claims_completeness():
    body='<table><tr><th>№</th><th>Код поступающего</th><th>Сумма баллов</th><th>Оригинал</th></tr><tr><td>1</td><td>PRIVATE-CODE</td><td>247</td><td>Да</td></tr></table><a rel="next" href="?page=2">Next</a>'.encode()
    result=inventory.inspect_page(body)
    assert result['pageKind']=='candidate-table'
    evidence=result['listEvidence'][0]
    assert evidence['columns']==['rank','candidate-code','score','original-document']
    assert evidence['paginationDetected'] and evidence['complete'] is False
    assert 'PRIVATE-CODE' not in str(result) and '247' not in str(evidence['columns'])


def test_cache_path_escape_and_body_tampering_are_refused(tmp_path,monkeypatch):
    monkeypatch.setattr(inventory,'observe',lambda *_args,**_kwargs:dict(bodyFile='../outside',payloadHash='0'*64))
    with pytest.raises(ValueError,match='cache path'):inventory.inspect_observation('https://example.edu/',tmp_path)
    name='0'*64+'.body';(tmp_path/name).write_bytes(b'tampered')
    monkeypatch.setattr(inventory,'observe',lambda *_args,**_kwargs:dict(bodyFile=name,payloadHash='0'*64))
    with pytest.raises(ValueError,match='hash mismatch'):inventory.inspect_observation('https://example.edu/',tmp_path)


def test_nested_layout_table_does_not_duplicate_real_candidate_tables():
    inner='<table><tr><th>№</th><th>Уникальный код поступающего</th><th>Конкурсные баллы</th></tr><tr><td>1</td><td>FIXTURE-1</td><td>200</td></tr></table>'
    result=inventory.inspect_page(('<table><tr><td>'+inner+'</td></tr></table>').encode())
    assert len(result['listEvidence'])==1 and result['listEvidence'][0]['observedRows']==1


def test_loading_placeholder_does_not_count_as_a_candidate_entry():
    body = ('<table><tr><th>Код поступающего</th><th>Сумма баллов</th></tr>'
            '<tr><td colspan="2">Списки обновляются</td></tr></table>').encode()
    table, = inventory.inspect_page(body)['listEvidence']
    assert table['observedRows'] == 1
    assert table['populatedRows'] == 0


def test_rating_cards_report_only_shape_and_populated_rows():
    body = '''
<div>Количество бюджетных мест в конкурсной группе по всем условиям поступления: 12</div>
<div class="tablelike__table">
  <div class="tablelike__table-head"><div class="tablelike__table-row">
    <div>ID профиля ЕПГУ</div>
    <div>Общий балл</div>
  </div></div>
  <div class="tablelike__table-body rating">
    <div class="rating__table-subheader">На общих основаниях</div>
    <div class="rating__card"><div class="rating__card__content">
      <div class="tablelike__table-row"><div>TEST-PRIVATE</div><div>250</div></div>
    </div></div>
  </div>
</div>
'''.encode()
    result = inventory.inspect_page(body)
    table, = result['listEvidence']
    assert table['columns'] == ['candidate-code', 'score']
    assert table['populatedRows'] == 1 and not table['complete']
    assert table['publishedBudgetSeats'] == 12
    assert table['observedCardsBySection'] == {'general': 1}
    assert 'TEST-PRIVATE' not in str(result)


def test_data_cell_header_is_not_counted_as_an_applicant():
    body = ('<table><tr><td>Уникальный код</td><td>Сумма баллов</td></tr>'
            '<tr><td>TEST-PRIVATE</td><td>250</td></tr></table>').encode()
    table, = inventory.inspect_page(body)['listEvidence']
    assert table['observedRows'] == table['populatedRows'] == 1
    assert table['primaryColumns'] == ['candidate-code', 'score']
    assert 'TEST-PRIVATE' not in str(table)
