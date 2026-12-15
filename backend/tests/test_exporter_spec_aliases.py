"""Regression: smart-lock metadata renamed five fields while model values kept old names."""
import pytest
from openpyxl import load_workbook
from app.core.config import settings
from app.models.schemas import Category, CleanJobRecord, MatchResult, MetadataSpec, ModelRecord, ModelSpec, RawDataRecord
from app.services import exporter

ALIASES = [('续航方式', '续航方案', '双锂电池'), ('人员检测', '人员监测', '支持'),
           ('人脸识别', '人脸识别开锁', '3D'), ('指静脉', '指静脉开锁', '不支持'),
           ('掌静脉', '掌静脉开锁', '不支持')]

@pytest.fixture
def seed(db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, 'EXPORT_DIR', str(tmp_path))
    db.add(Category(code='smart_lock', name='智能门锁'))
    job = CleanJobRecord(category_code='smart_lock', platform='tmall', status='done', source_scope={'months':[202611]})
    db.add(job); db.flush()
    model = ModelRecord(brand_code='德施曼', model_code='大圣Q5F Pro', category_code='smart_lock', status='active')
    db.add(model); db.flush()
    raw = RawDataRecord(file_id=1, item_id='618537335558', month=202611, platform='tmall', item_name='智能锁')
    db.add(raw); db.flush()
    match = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id, match_status='url_matched', is_disabled=0)
    db.add(match)
    for i, (current, old, value) in enumerate(ALIASES):
        db.add(MetadataSpec(category_code='smart_lock', spec_name=current, spec_type='text', sort_order=i))
        db.add(ModelSpec(model_id=model.id, spec_name=old, spec_value=value))
    db.commit()
    return job, model, match


def read(result):
    workbook = load_workbook(result[0]['path'], read_only=True)
    try:
        sheet = workbook['智能门锁-已处理']
        rows = list(sheet.values)
        return rows[0], [dict(zip(rows[0], row)) for row in rows[1:]]
    finally:
        workbook.close()

@pytest.mark.parametrize('status', ['url_matched', 'matched', 'confirmed', 'ai_confirmed'])
@pytest.mark.parametrize('entry', ['task', 'filters'])
def test_legacy_names_export_current_headers_and_values(db, seed, status, entry):
    job, model, match = seed
    match.match_status = status; db.commit()
    files = (exporter.export_match_job(db, job.id) if entry == 'task' else
             exporter.export_match_filters(db, [202611], 'smart_lock', ['tmall']))
    headers, rows = read(files)
    assert len(rows) == 1
    for current, old, value in ALIASES:
        assert rows[0][current] == value
        assert old not in headers
    # Downloading resolves names without modifying source data.
    assert {s.spec_name for s in db.query(ModelSpec)} == {old for _, old, _ in ALIASES}

@pytest.mark.parametrize('value', ['虹膜', '0', '-', '', None])
def test_current_name_always_wins_including_explicit_empty(db, seed, value):
    job, model, _ = seed
    db.add(ModelSpec(model_id=model.id, spec_name='人脸识别', spec_value=value)); db.commit()
    _, rows = read(exporter.export_match_job(db, job.id))
    assert rows[0]['人脸识别'] == (value or None)


def test_aliases_are_scoped_and_missing_values_stay_empty(db, seed):
    job, model, _ = seed
    db.add(MetadataSpec(category_code='smart_lock', spec_name='没有数据', spec_type='text'))
    # Identical old field names in another category must not acquire lock semantics.
    db.add(Category(code='other', name='其他'))
    db.add(MetadataSpec(category_code='other', spec_name='续航方式', spec_type='text'))
    other = ModelRecord(brand_code='其他', model_code='其他', category_code='other'); db.add(other); db.flush()
    db.add(ModelSpec(model_id=other.id, spec_name='续航方案', spec_value='不可串用'))
    raw = RawDataRecord(file_id=1, item_id='other', month=202611, platform='tmall'); db.add(raw); db.flush()
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=other.id, match_status='matched'))
    db.commit()
    result = exporter.export_match_job(db, job.id)
    _, rows = read(result)
    assert rows[0]['没有数据'] is None
    w = load_workbook(result[0]['path'], read_only=True)
    try:
        values = list(w['其他-已处理'].values)
        assert values[1][values[0].index('续航方式')] is None
    finally:
        w.close()


def test_keyset_pages_task_isolation_and_latest_value(db, seed, monkeypatch):
    job, model, match = seed
    # Force the real iterator through multiple batches.
    original = exporter._iter_keyset
    monkeypatch.setattr(exporter, '_iter_keyset', lambda query, col: original(query, col, page_size=1))
    for n, disabled, job_id in [(1, 0, job.id), (2, 1, job.id), (3, 0, job.id + 1)]:
        raw = RawDataRecord(file_id=1, item_id=str(n), month=202611, platform='tmall'); db.add(raw); db.flush()
        db.add(MatchResult(clean_job_id=job_id, raw_data_id=raw.id, model_id=model.id, match_status='confirmed', is_disabled=disabled))
    db.commit()
    assert len(read(exporter.export_match_job(db, job.id))[1]) == 2
    old_file = exporter.export_match_job(db, job.id)
    db.query(ModelSpec).filter_by(model_id=model.id, spec_name='续航方案').one().spec_value='新电池'
    db.commit()
    assert read(old_file)[1][0]['续航方式'] == '双锂电池'
    assert read(exporter.export_match_job(db, job.id))[1][0]['续航方式'] == '新电池'
