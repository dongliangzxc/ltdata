"""Cross-page exports through the actual review API, including old snapshot compatibility."""
from io import BytesIO

from openpyxl import load_workbook
from tests.test_model_review import harness, group, select

from app.models.schemas import (
    CleanTaskRun, ItemUrlMapping, MatchResult, ModelRecord, ModelReviewBatch, ModelSpec, RawDataRecord,
)
from app.services import model_review_export as export
from app.services.model_review import row_version, spec_version


def scope(n, groups=1, keyword=""):
    return dict(all_matching=True, expected_count=n, expected_groups=groups, keyword=keyword)


def test_export_more_than_100_groups_and_5000_products(harness):
    h = harness
    models = [ModelRecord(category_code="tablet", brand_code="B", model_code=f"Z{i}") for i in range(100)]
    h.db.add_all(models)
    h.db.flush()
    mids = [h.model] * 5001 + [m.id for m in models]
    h.db.bulk_insert_mappings(RawDataRecord, [
        dict(id=100+i, file_id=1, platform="jd", month=202612, item_name="命中", item_id=f"X{i}", sales_qty=2)
        for i in range(len(mids))])
    h.db.bulk_insert_mappings(MatchResult, [
        dict(id=100+i, clean_job_id=h.job, raw_data_id=100+i, model_id=mid, match_status="model_pending")
        for i, mid in enumerate(mids)])
    h.db.commit()
    select(h)  # same model, unmatched titles
    groups = [dict(group(h, key=mid), count=5001 if mid == h.model else 1) for mid in sorted(set(mids))]
    for payload in [scope(5101, 101, "命中"), dict(groups=groups, keyword="命中")]:
        response = h.client.post(h.path + "/export", json=payload)
        assert response.status_code == 200
        book = load_workbook(BytesIO(response.content), read_only=True)
        assert [r[0] for r in list(book.worksheets[0].values)[1:]] == list(range(100, 5201))
        summary = list(book.worksheets[1].values)[1:]
        assert len(summary) == 101 and summary[0][4:6] == (5001, 10002)
        assert sum(r[4] for r in summary) == 5101
    assert h.client.post(h.path + "/assign", json=dict(groups=groups, model_id=h.model)).status_code == 422
    assert h.client.post(h.path + "/assign", json=dict(groups=groups[:1], model_id=h.model)).status_code == 422
    assert h.client.post(h.path + "/approve", json={"batch_id": response.headers["x-review-batch"]}).json() == {
        "confirmed": 0, "attrs_pending": 5101, "updated": 5101}
    assert h.db.query(MatchResult).filter_by(match_status="model_pending").count() == 2


def test_scope_guard_and_queue(harness):
    h = harness
    select(h)
    for invalid in [{}, {"groups": []}, {"all_matching": True}, {**scope(2), "groups": [group(h)]},
                    scope(0), {"groups": [group(h), group(h)]}]:
        assert h.client.post(h.path + "/export", json=invalid).status_code == 422
    for stale in [scope(1), scope(2, 2), scope(2, keyword="零命中"), {"groups": [group(h, "confirmed")]}]:
        assert h.client.post(h.path + "/export", json=stale).status_code == 409
    h.db.add(CleanTaskRun(clean_job_id=h.job, state="queued", mode="full"))
    h.db.commit()
    assert h.client.post(h.path + "/export", json=scope(2)).status_code == 409
    assert h.db.query(ModelReviewBatch).count() == 0


def test_rollover_and_late_conflict_rollback(harness, monkeypatch):
    h = harness
    monkeypatch.setattr(export, "PAGE_SIZE", 1)
    monkeypatch.setattr(export, "SHEET_DATA_ROWS", 1)
    select(h)
    other = ModelRecord(category_code="tablet", brand_code="B", model_code="X")
    h.db.add(other)
    h.db.flush()
    h.db.get(MatchResult, h.rows[1]).model_id = other.id
    h.db.add_all([ModelSpec(model_id=h.model, spec_name="尺寸", spec_value="11"),
                  ModelSpec(model_id=h.model, spec_name="屏幕", spec_value="LCD")])
    raw = h.db.get(RawDataRecord, h.db.get(MatchResult, h.rows[1]).raw_data_id)
    raw.item_name = "=2+3"
    h.db.commit()
    result = h.client.post(h.path + "/export", json=scope(2, 2))
    book = load_workbook(BytesIO(result.content))
    assert book.sheetnames == ["机型核对明细", "机型核对明细_2", "机型汇总", "机型汇总_2"]
    assert all(s.max_row == 2 for s in book)
    assert book.worksheets[1]["C2"].value == "'=2+3"
    assert [s["A2"].value for s in book.worksheets[:2]] == h.rows[:2]
    assert h.client.get(h.path + "/batches").json()[0]["count"] == 2
    raw.price_raw = "changed"
    h.db.commit()
    approval = h.client.post(h.path + "/approve", json={"batch_id": result.headers["x-review-batch"]})
    assert approval.status_code == 409
    assert h.db.query(MatchResult).filter_by(match_status="model_pending").count() == 2
    assert h.db.query(ItemUrlMapping).count() == 0
    assert len(h.client.get(h.path + "/batches").json()) == 1


def test_legacy_snapshot_approval(harness):
    h = harness
    select(h)
    rows = [h.db.get(MatchResult, mid) for mid in h.rows[:2]]
    old = dict(rows=[row_version(m, h.db.get(RawDataRecord, m.raw_data_id)) for m in rows],
               models={str(h.model): spec_version(h.db, h.db.get(ModelRecord, h.model))})
    h.db.add(ModelReviewBatch(id="previous", operator=h.user.username, clean_job_id=h.job, snapshot=old))
    h.db.commit()
    assert h.client.get(h.path + "/batches").json()[0]["count"] == 2
    assert h.client.post(h.path + "/approve", json={"batch_id": "previous"}).json()["attrs_pending"] == 2
