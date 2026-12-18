"""Camera regression through both real workbook entry points."""
import pytest
from app.services import exporter
from app.models.schemas import Category, CleanJobRecord, MatchResult, MetadataSpec, ModelRecord, ModelSpec, RawDataRecord
from openpyxl import load_workbook

FIELDS = [
    ("使用场景", "使用场所", "室内"),
    ("产品形态", "产品形态", "云台"),
    ("双目/多目", "单目&多目", "单目"),
    ("是否带屏", "大屏", "不支持"),
    ("联网方式", "联网方式", "WIFI"),
    ("像素", "像素", "500万"),
    ("供电方式", "供电方式", "电源"),
    ("低功耗", "低功耗", "不支持"),
]


@pytest.mark.parametrize("platform", ["jd", "tmall"])
@pytest.mark.parametrize("entry", ["task", "filters"])
@pytest.mark.parametrize("status", ["confirmed", "matched", "url_matched", "ai_confirmed"])
def test_camera_export(db, tmp_path, monkeypatch, platform, entry, status):
    monkeypatch.setattr(exporter.settings, "EXPORT_DIR", str(tmp_path))
    job = CleanJobRecord(category_code="camera", platform=platform, status="reviewing", source_scope={"months": [202611]})
    model = ModelRecord(category_code="camera", brand_code="萤石", series="C6C", model_code="500万")
    raw = RawDataRecord(file_id=1, item_id="10073307786457", platform=platform, month=202611)
    db.add_all([Category(code="camera", name="监控摄像头"), job, model, raw])
    db.flush()
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id, match_status=status, is_disabled=0))
    for i, (current, old, value) in enumerate(FIELDS):
        db.add(MetadataSpec(category_code="camera", spec_name=current, spec_type="text", sort_order=i))
        db.add(ModelSpec(model_id=model.id, spec_name=old, spec_value=value))
    db.commit()
    files = (exporter.export_match_job(db, job.id) if entry == "task" else
             exporter.export_match_filters(db, [202611], "camera", [platform]))
    book = load_workbook(files[0]["path"], read_only=True)
    try:
        headers, row = book["监控摄像头-已处理"].values
        assert list(headers[-8:]) == [f[0] for f in FIELDS]
        assert list(row[-8:]) == [f[2] for f in FIELDS]
        assert all(old not in headers for current, old, _ in FIELDS if current != old)
    finally:
        book.close()
    assert dict(db.query(ModelSpec.spec_name, ModelSpec.spec_value).all()) == {old: v for _, old, v in FIELDS}


@pytest.mark.parametrize("current,old,value", [f for f in FIELDS if f[0] != f[1]])
@pytest.mark.parametrize("override", ["新值", "", None, "0", "-"])
def test_camera_exact_names_and_clear(current, old, value, override):
    read = exporter._export_spec_value
    assert read("camera", {old: value, current: override}, current) == override
    assert read("camera", {old: override}, current) == override
    assert read("camera", {old + "1": value}, current) == ""
    assert read("smart_lock", {old: value}, current) == ""
    assert read("camera", {"续航方案": "锂电池"}, "续航方式") == ""
