"""Model-owned specs, staged manual decisions, export snapshots and isolation."""
from datetime import datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api.match_api import router as match_router
from app.api.model_review_api import router as review_router
from app.api.models_api import router as models_router
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import (
    Category, BrandRecord, ModelRecord, MetadataSpec, ModelSpec, MatchResult, ItemUrlMapping,
    RawDataRecord, CleanJobRecord, UploadFileRecord, CleanTaskRun, ModelReviewBatch, CategoryExtraField,
)
from app.services.model_review import model_spec_states, spec_version, valid_spec_value


@pytest.fixture()
def harness(db):
    app = FastAPI()
    for router in (match_router, review_router, models_router):
        app.include_router(router)
    user = SimpleNamespace(username="reviewer", is_admin=1, category_permissions=[], permissions=["processing_workbench"])
    def database():
        try:
            yield db
        finally:
            db.rollback()
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = lambda: user
    db.add_all([Category(code="tablet", name="智能平板"), Category(code="projector", name="投影"), Category(code="headphone", name="耳机"),
                BrandRecord(brand_code="B", brand_name="验收品牌", status="active"),
                CategoryExtraField(category_code="tablet", field_key="series", field_label="产品系列", required=1)])
    upload = UploadFileRecord(filename="review.xlsx", platform="jd", status="done")
    db.add(upload); db.flush()
    job = CleanJobRecord(status="reviewing", category_code="tablet", file_ids=[upload.id])
    other = CleanJobRecord(status="reviewing", category_code="projector", file_ids=[upload.id])
    model = ModelRecord(category_code="tablet", brand_code="B", model_code="8+128G", series="Tab A", status="active")
    db.add_all([job, other, model]); db.flush()
    db.add_all([MetadataSpec(category_code="tablet", spec_name="尺寸", spec_type="数值型", required=1, decimal_places=1),
                MetadataSpec(category_code="tablet", spec_name="屏幕", spec_type="枚举型", spec_values="LCD,OLED", required=1),
                MetadataSpec(category_code="tablet", spec_name="备注", spec_type="文本型", required=0)])
    rows = []
    for i in range(3):
        raw = RawDataRecord(file_id=upload.id, platform="jd", month=202611, item_id=f"SKU-{i}",
                            item_name="相同标题" if i < 2 else "其他商品", item_url=f"https://item.jd.com/{i}.html", sales_qty=10)
        db.add(raw); db.flush()
        mr = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, match_status="pending", brand_identified=1)
        db.add(mr); db.flush(); rows.append(mr.id)
    db.commit()
    client = TestClient(app)
    return SimpleNamespace(client=client, user=user, db=db, job=job.id, other=other.id, model=model.id, rows=rows,
                           path=f"/api/match/{job.id}/model-review")


def select(h, ids=None, model=None):
    return [h.client.put(f"/api/match/confirm/{id}", json={"model_id": model or h.model}) for id in (ids or h.rows[:2])]


def group(h, status="model_pending", key=None):
    return {"key": key or h.model, "status": status}


def export_and_approve(h):
    response = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    assert response.status_code == 200, response.text
    batch = response.headers["x-review-batch"]
    result = h.client.post(h.path + "/approve", json={"batch_id": batch})
    assert result.status_code == 200, result.text
    return batch


def detail(h, status="attrs_pending"):
    response = h.client.get(h.path + "/items", params=group(h, status))
    assert response.status_code == 200, response.text
    return response.json()


def test_incomplete_selection_defers_confirmation_and_url_mapping(harness):
    h = harness
    responses = select(h)
    assert all(r.status_code == 200 for r in responses)
    assert all(r.json()["match_status"] == "model_pending" for r in responses)
    assert h.db.query(ItemUrlMapping).count() == 0
    result = h.client.get(f"/api/match/{h.job}/summary").json()
    assert (result["model_pending"], result["confirmed"], result["pending"]) == (2, 0, 1)
    groups = h.client.get(h.path).json()
    staged = next(g for g in groups["items"] if g["status"] == "model_pending")
    assert staged["item_count"] == 2
    assert staged["model"]["missing_required_specs"] == ["尺寸", "屏幕"]
    normal = h.client.get(f"/api/match/{h.job}/pending", params={"status": "model_pending"})
    assert normal.json()["total"] == 2
    assert h.client.get(f"/api/match/{h.job}/reviewed").json()["total"] == 0


def test_complete_model_directly_confirms_and_reuses_attributes(harness):
    h = harness
    h.db.add_all([ModelSpec(model_id=h.model, spec_name="尺寸", spec_value="11.0"), ModelSpec(model_id=h.model, spec_name="屏幕", spec_value="LCD")]); h.db.commit()
    response = select(h, h.rows[:1])[0]
    assert response.json()["match_status"] == "confirmed"
    assert h.db.query(ItemUrlMapping).count() == 1
    assert h.client.get("/api/models", params={"category_code": "tablet"}).json()["items"][0]["attributes_complete"] is True


def test_create_model_without_specs_keeps_identity_requirements(harness):
    h = harness
    response = h.client.post("/api/models", json={"brand_code": "B", "category_code": "tablet", "series": "Tab B", "specs": []})
    assert response.status_code == 200, response.text
    assert response.json()["attributes_complete"] is False
    response = h.client.post("/api/models", json={"brand_code": "B", "category_code": "tablet", "series": "", "specs": []})
    assert response.status_code == 422


@pytest.mark.parametrize("method", ["batch", "same-title", "assign"])
def test_all_manual_entries_use_shared_incomplete_status(harness, method):
    h = harness
    if method == "batch":
        response = h.client.post(f"/api/match/{h.job}/batch-confirm", json={"mode": "ids", "ids": h.rows[:2], "model_id": h.model})
    elif method == "same-title":
        response = h.client.post(f"/api/match/items/{h.rows[0]}/same-title-confirm", json={"model_id": h.model})
    else:
        response = h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -id) for id in h.rows[:2]], "model_id": h.model})
    assert response.status_code == 200, response.text
    assert response.json()["model_pending"] == 2
    assert [h.db.get(MatchResult, id).match_status for id in h.rows[:2]] == ["model_pending"] * 2
    assert h.db.query(ItemUrlMapping).count() == 0


def test_export_is_snapshot_not_approval_and_excel_contains_real_rows(harness):
    h = harness
    select(h)
    response = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content))
    assert workbook.sheetnames == ["机型核对明细", "机型汇总"]
    assert workbook.worksheets[0].max_row == 3
    assert list(workbook.worksheets[0].values)[1][0] == h.rows[0]
    assert h.db.get(MatchResult, h.rows[0]).match_status == "model_pending"
    batch = response.headers["x-review-batch"]
    select(h, h.rows[2:])  # Later additions to this model must not join the old snapshot.
    approved = h.client.post(h.path + "/approve", json={"batch_id": batch})
    assert approved.json()["updated"] == 2
    assert h.db.get(MatchResult, h.rows[2]).match_status == "model_pending"
    assert h.client.post(h.path + "/approve", json={"batch_id": batch}).status_code == 409
    assert h.client.get(h.path + "/batches").json() == []


@pytest.mark.parametrize("change", ["record", "model", "spec", "field", "raw", "expired"])
def test_stale_export_rejects_atomically(harness, change):
    h = harness
    select(h)
    response = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    batch_id = response.headers["x-review-batch"]
    if change == "record":
        h.db.get(MatchResult, h.rows[0]).reviewed_at = datetime.utcnow() + timedelta(seconds=1)
    elif change == "model":
        h.db.get(ModelRecord, h.model).series = "Updated"
    elif change == "spec":
        h.db.add(ModelSpec(model_id=h.model, spec_name="尺寸", spec_value="11"))
    elif change == "field":
        h.db.query(MetadataSpec).filter_by(spec_name="尺寸").one().required = 0
    elif change == "raw":
        raw = h.db.get(RawDataRecord, h.db.get(MatchResult, h.rows[0]).raw_data_id)
        raw.item_name = "导出后商品标题发生变化"
    else:
        h.db.get(ModelReviewBatch, batch_id).created_at = datetime.utcnow() - timedelta(days=8)
    h.db.commit()
    result = h.client.post(h.path + "/approve", json={"batch_id": batch_id})
    assert result.status_code == 409, result.text
    assert all(h.db.get(MatchResult, id).match_status == "model_pending" for id in h.rows[:2])


def test_model_attributes_draft_complete_and_other_task_isolation(harness):
    h = harness
    select(h); export_and_approve(h)
    other_row = MatchResult(clean_job_id=h.other, raw_data_id=h.db.get(MatchResult, h.rows[0]).raw_data_id,
                            model_id=h.model, match_status="model_pending", matched_by="manual")
    h.db.add(other_row); h.db.commit(); other_id = other_row.id
    payload = {"groups": [group(h, "attrs_pending")], "model_id": h.model, "version": detail(h)["version"],
               "specs": {"尺寸": "11"}, "confirm": True}
    assert h.client.put(h.path + "/specs", json=payload).status_code == 422
    assert h.db.query(ModelSpec).count() == 0
    payload["confirm"] = False
    response = h.client.put(h.path + "/specs", json=payload)
    assert response.status_code == 200, response.text
    assert h.db.get(MatchResult, h.rows[0]).match_status == "attrs_pending"
    old_version = payload["version"]
    payload.update(version=response.json()["version"], specs={"屏幕": "OLED"}, confirm=True)
    response = h.client.put(h.path + "/specs", json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["confirmed"] == 2
    assert h.db.query(ModelRecord).count() == 1
    assert h.db.query(ModelSpec).count() == 2
    assert h.db.get(MatchResult, other_id).match_status == "model_pending"
    assert h.db.query(ItemUrlMapping).count() == 2
    assert spec_version(h.db, h.db.get(ModelRecord, h.model)) != old_version
    response = select(h, h.rows[2:])[0]
    assert response.json()["match_status"] == "confirmed"


def test_attribute_concurrency_and_undefined_fields(harness):
    h = harness
    select(h); export_and_approve(h)
    payload = {"groups": [group(h, "attrs_pending")], "model_id": h.model, "version": detail(h)["version"], "specs": {"不存在": "x"}}
    assert h.client.put(h.path + "/specs", json=payload).status_code == 422
    payload["specs"] = {"尺寸": "11"}
    h.db.add(ModelSpec(model_id=h.model, spec_name="备注", spec_value="另一个人修改")); h.db.commit()
    assert h.client.put(h.path + "/specs", json=payload).status_code == 409
    assert h.db.query(ModelSpec).filter_by(spec_name="尺寸").count() == 0


def test_permissions_scope_busy_and_cross_category(harness):
    h = harness
    h.user.is_admin = 0; h.user.category_permissions = ["projector"]
    assert h.client.get(h.path).status_code == 404
    assert h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model}).status_code == 404
    h.user.is_admin = 1
    foreign = ModelRecord(brand_code="B", category_code="projector", model_code="P1", status="active")
    h.db.add(foreign); h.db.commit()
    assert select(h, h.rows[:1], foreign.id)[0].status_code == 422
    assert h.db.get(MatchResult, h.rows[0]).match_status == "pending"
    h.db.add(CleanTaskRun(clean_job_id=h.job, state="queued", mode="full")); h.db.commit()
    assert select(h, h.rows[:1])[0].status_code == 409


def test_disabled_or_deleted_model_cannot_approve(harness):
    h = harness
    select(h)
    response = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    h.db.get(MatchResult, h.rows[0]).is_disabled = 1; h.db.commit()
    assert h.client.post(h.path + "/approve", json={"batch_id": response.headers["x-review-batch"]}).status_code == 409


def test_staged_revert_and_rerun_restore(harness):
    from app.api.clean import _manual_review_snapshot, _restore_manual_reviews
    h = harness
    select(h)
    snapshot = _manual_review_snapshot(h.db, h.job)
    assert len(snapshot) == 2
    for id in h.rows[:2]:
        h.db.get(MatchResult, id).match_status = "pending"
    h.db.flush()
    _restore_manual_reviews(h.db, h.job, snapshot); h.db.commit()
    assert h.db.get(MatchResult, h.rows[0]).match_status == "model_pending"
    assert h.db.query(ItemUrlMapping).count() == 0
    result = h.client.post(f"/api/match/items/{h.rows[0]}/revert")
    assert result.status_code == 200, result.text
    assert result.json()["match_status"] == "pending"


@pytest.mark.parametrize("value,valid", [("-", False), ("NaN", False), ("Infinity", False), ("11.23", False), ("11.2", True)])
def test_numeric_spec_validation(value, valid):
    definition = SimpleNamespace(spec_type="数值型", decimal_places=1)
    assert valid_spec_value(definition, value) is valid


def test_other_categories_keep_confirmation_behavior(harness):
    h = harness
    h.db.get(CleanJobRecord, h.job).category_code = "headphone"
    h.db.get(ModelRecord, h.model).category_code = "headphone"
    h.db.commit()
    assert select(h, h.rows[:1])[0].json()["match_status"] == "confirmed"


def test_task_export_includes_both_stages(harness, tmp_path, monkeypatch):
    from app.services.exporter import export_match_job
    from app.core.config import settings
    h = harness
    select(h); export_and_approve(h); select(h, h.rows[2:])
    monkeypatch.setattr(settings, "EXPORT_DIR", str(tmp_path))
    result = export_match_job(h.db, h.job)
    book = load_workbook(result[0]["path"])
    assert "机型待核对" in book.sheetnames and "待补型号属性" in book.sheetnames
    assert book["待补型号属性"].max_row == 3


def test_filtered_export_does_not_sweep_other_products_of_same_model(harness):
    h = harness
    select(h, h.rows)
    response = h.client.get(h.path, params={"keyword": "其他商品"})
    assert response.json()["items"][0]["item_count"] == 1
    exported = h.client.post(h.path + "/export", json={"groups": [group(h)], "keyword": "其他商品"})
    assert exported.status_code == 200, exported.text
    assert load_workbook(BytesIO(exported.content)).worksheets[0].max_row == 2
    approved = h.client.post(h.path + "/approve", json={"batch_id": exported.headers["x-review-batch"]})
    assert approved.json()["updated"] == 1
    assert [h.db.get(MatchResult, id).match_status for id in h.rows] == ["model_pending", "model_pending", "attrs_pending"]


def test_changed_group_count_requires_refresh(harness):
    h = harness
    select(h)
    response = h.client.post(h.path + "/export", json={"groups": [{**group(h), "count": 1}]})
    assert response.status_code == 409
    assert h.db.query(ModelReviewBatch).count() == 0


def test_publish_counts_staged_rows_as_pending(harness, monkeypatch):
    from app.services import publisher
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models.analytics_db import AnalyticsBase
    h = harness
    select(h)
    engine = create_engine("sqlite:///:memory:")
    AnalyticsBase.metadata.create_all(engine)
    monkeypatch.setattr(publisher, "_ensure_analytics_tables", lambda: None)
    with Session(engine) as analytics:
        result = publisher.run_publish(h.db, analytics, h.job)
    assert result == {"published_count": 0, "skipped_pending_count": 3}


def test_platform_progress_keeps_both_stages_pending(harness):
    from app.api.stats_api import _progress_stats
    from app.models.schemas import DispatchBatch, DispatchItem, CleanJobItemRecord
    h = harness
    raws = [h.db.get(RawDataRecord, h.db.get(MatchResult, id).raw_data_id) for id in h.rows]
    batch = DispatchBatch(file_id=raws[0].file_id, status="done", total_rows=3, dispatched_rows=3)
    h.db.add(batch); h.db.flush()
    h.db.get(CleanJobRecord, h.job).dispatch_batch_id = batch.id
    for raw in raws:
        raw.month = 202611
        h.db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="tablet"))
        h.db.add(CleanJobItemRecord(clean_job_id=h.job, raw_data_id=raw.id, category_code="tablet", platform="jd", dispatch_batch_id=batch.id))
    h.db.commit()
    select(h)
    assert _progress_stats(h.db)["pending"] == 3
    assert _progress_stats(h.db)["processed"] == 0
    export_and_approve(h)
    assert _progress_stats(h.db)["pending"] == 3
    assert _progress_stats(h.db)["confirmed"] == 0


def test_assign_clears_only_current_category_exclusion(harness):
    from app.services.exclusion_store import upsert_exclusion_for_raw
    from app.models.schemas import ItemExclusion
    h = harness
    raw = h.db.get(RawDataRecord, h.db.get(MatchResult, h.rows[0]).raw_data_id)
    upsert_exclusion_for_raw(h.db, raw, "tablet")
    upsert_exclusion_for_raw(h.db, raw, "projector")
    h.db.commit()
    response = h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model})
    assert response.status_code == 200, response.text
    assert [row.category_code for row in h.db.query(ItemExclusion).all()] == ["projector"]


def test_final_confirmation_clears_intervening_exclusion(harness):
    from app.services.exclusion_store import upsert_exclusion_for_raw
    from app.models.schemas import ItemExclusion
    h = harness
    select(h); export_and_approve(h)
    raw = h.db.get(RawDataRecord, h.db.get(MatchResult, h.rows[0]).raw_data_id)
    upsert_exclusion_for_raw(h.db, raw, "tablet"); h.db.commit()
    response = h.client.put(h.path + "/specs", json={"groups": [group(h, "attrs_pending")], "model_id": h.model,
        "version": detail(h)["version"], "specs": {"尺寸": "11", "屏幕": "LCD"}, "confirm": True})
    assert response.status_code == 200, response.text
    assert h.db.query(ItemExclusion).count() == 0


@pytest.mark.parametrize("category", ["tablet", "projector"])
@pytest.mark.parametrize("auto_confirm,expected", [(None, "model_pending"), (False, "model_pending"), (True, "confirmed")])
def test_complete_model_assignment_respects_page_switch_only(harness, category, auto_confirm, expected):
    h = harness
    h.db.get(CleanJobRecord, h.job).category_code = category
    h.db.get(ModelRecord, h.model).category_code = category
    if category == "tablet":
        h.db.add_all([ModelSpec(model_id=h.model, spec_name="尺寸", spec_value="11"), ModelSpec(model_id=h.model, spec_name="屏幕", spec_value="LCD")])
    else:
        h.db.add(MetadataSpec(category_code="projector", spec_name="亮度", spec_type="数值型", required=1))
        h.db.add(ModelSpec(model_id=h.model, spec_name="亮度", spec_value="2000"))
    h.db.commit()
    payload = {"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model}
    if auto_confirm is not None:
        payload["auto_confirm_complete"] = auto_confirm
    response = h.client.post(h.path + "/assign", json=payload)
    assert response.status_code == 200, response.text
    assert h.db.get(MatchResult, h.rows[0]).match_status == expected
    assert response.json()["confirmed"] == (1 if expected == "confirmed" else 0)
    assert h.db.query(ItemUrlMapping).count() == (1 if expected == "confirmed" else 0)
    assert h.client.get(h.path + "/items", params=group(h, expected)).json()["model"]["attributes_complete"] is True
    # The dedicated page preference must not alter ordinary manual confirmation.
    assert select(h, h.rows[1:2])[0].json()["match_status"] == "confirmed"


def test_switch_on_still_defers_incomplete_model(harness):
    h = harness
    response = h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model,
                                                       "auto_confirm_complete": True})
    assert response.status_code == 200, response.text
    assert response.json() == {"updated": 1, "confirmed": 0, "model_pending": 1}
    assert h.db.query(ItemUrlMapping).count() == 0


def test_review_mixed_complete_and_incomplete_models_splits_exact_batch(harness, monkeypatch):
    from app.api import model_review_api
    h = harness
    full = ModelRecord(category_code="tablet", brand_code="B", model_code="8+256G", series="Full", status="active")
    h.db.add(full); h.db.flush()
    h.db.add_all([ModelSpec(model_id=full.id, spec_name="尺寸", spec_value="11"), ModelSpec(model_id=full.id, spec_name="屏幕", spec_value="LCD")])
    h.db.get(CleanJobRecord, h.other).category_code = "tablet"
    shared = MatchResult(clean_job_id=h.other, raw_data_id=h.db.get(MatchResult, h.rows[0]).raw_data_id, model_id=full.id,
                         match_status="model_pending", matched_by="manual")
    h.db.add(shared); h.db.commit(); full_id, shared_id = full.id, shared.id
    hooks = []
    monkeypatch.setattr(model_review_api, "_run_post_confirm_hooks", lambda db, ids: hooks.append(ids))
    for id, model_id in [(h.rows[0], full_id), (h.rows[1], h.model)]:
        result = h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -id)], "model_id": model_id})
        assert result.json()["model_pending"] == 1
    assert hooks == []
    exported = h.client.post(h.path + "/export", json={"groups": [group(h, key=full_id), group(h)]})
    assert exported.status_code == 200, exported.text
    # Another same-model row selected later must not join the exported snapshot.
    h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[2])], "model_id": full_id})
    batch_id = exported.headers["x-review-batch"]
    result = h.client.post(h.path + "/approve", json={"batch_id": batch_id})
    assert result.status_code == 200, result.text
    assert result.json() == {"updated": 2, "confirmed": 1, "attrs_pending": 1}
    assert [h.db.get(MatchResult, id).match_status for id in h.rows] == ["confirmed", "attrs_pending", "model_pending"]
    assert h.db.get(MatchResult, shared_id).match_status == "model_pending"
    assert hooks == [[h.rows[0]]]
    assert h.db.query(ItemUrlMapping).count() == 1
    assert h.db.query(ModelSpec).filter_by(model_id=full_id).count() == 2
    assert h.client.post(h.path + "/approve", json={"batch_id": batch_id}).status_code == 409
    reverted = h.client.post(f"/api/match/items/{h.rows[0]}/revert")
    assert reverted.status_code == 200 and reverted.json()["match_status"] == "model_pending"


def test_complete_model_changed_after_export_requires_new_review(harness):
    h = harness
    h.db.add_all([ModelSpec(model_id=h.model, spec_name="尺寸", spec_value="11"), ModelSpec(model_id=h.model, spec_name="屏幕", spec_value="LCD")])
    h.db.commit()
    h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model})
    exported = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    h.db.query(ModelSpec).filter_by(model_id=h.model, spec_name="屏幕").one().spec_value = ""
    h.db.commit()
    response = h.client.post(h.path + "/approve", json={"batch_id": exported.headers["x-review-batch"]})
    assert response.status_code == 409
    assert h.db.get(MatchResult, h.rows[0]).match_status == "model_pending"
    assert h.db.query(ItemUrlMapping).count() == 0


def test_no_required_fields_still_wait_for_review_with_switch_off(harness):
    h = harness
    h.db.query(MetadataSpec).update({MetadataSpec.required: 0}); h.db.commit()
    response = h.client.post(h.path + "/assign", json={"groups": [group(h, "pending", -h.rows[0])], "model_id": h.model})
    assert response.json()["model_pending"] == 1
    exported = h.client.post(h.path + "/export", json={"groups": [group(h)]})
    approved = h.client.post(h.path + "/approve", json={"batch_id": exported.headers["x-review-batch"]})
    assert approved.status_code == 200, approved.text
    assert approved.json() == {"updated": 1, "confirmed": 1, "attrs_pending": 0}
    assert h.db.get(MatchResult, h.rows[0]).match_status == "confirmed"


@pytest.mark.parametrize("category", ["vrar", "headphone", "soundbar", "edu_tablet", "eink_tablet", "power_bank", "camera", "future_category"])
def test_all_categories_share_review_attributes_and_direct_confirmation(harness, category):
    h = harness
    if not h.db.query(Category).filter_by(code=category).first():
        h.db.add(Category(code=category, name=f"验收{category}"))
    h.db.get(CleanJobRecord, h.job).category_code = category
    h.db.get(ModelRecord, h.model).category_code = category
    h.db.query(MetadataSpec).filter_by(category_code="tablet").update({MetadataSpec.category_code: category})
    h.db.commit()
    listed = h.client.get('/api/models', params={'category_code':category}).json()['items'][0]
    assert listed['attribute_workflow'] is True and listed['attributes_complete'] is False
    assigned = h.client.post(h.path + '/assign', json={'groups':[group(h,'pending',-h.rows[0])],'model_id':h.model})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()['model_pending'] == 1
    export_and_approve(h)
    response = h.client.put(h.path + '/specs', json={'groups':[group(h,'attrs_pending')],'model_id':h.model,
        'version':detail(h)['version'],'specs':{'尺寸':'11','屏幕':'OLED'},'confirm':True})
    assert response.status_code == 200, response.text
    assert h.db.get(MatchResult,h.rows[0]).match_status == 'confirmed'
    # A complete model still waits for review with the switch off, for any category.
    assigned = h.client.post(h.path + '/assign', json={'groups':[group(h,'pending',-h.rows[1])],'model_id':h.model})
    assert assigned.json()['model_pending'] == 1
    exported = h.client.post(h.path + '/export', json={'groups':[group(h)]})
    approved = h.client.post(h.path + '/approve', json={'batch_id':exported.headers['x-review-batch']})
    assert approved.json() == {'updated':1,'confirmed':1,'attrs_pending':0}
    direct = h.client.post(h.path + '/assign', json={'groups':[group(h,'pending',-h.rows[2])],'model_id':h.model,'auto_confirm_complete':True})
    assert direct.json()['confirmed'] == 1
    assert h.db.query(ItemUrlMapping).count() == 3


def test_missing_category_does_not_offer_model_review(harness):
    h = harness
    h.db.get(CleanJobRecord,h.job).category_code = None
    h.db.get(CleanJobRecord,h.job).dispatch_category_code = None
    h.db.commit()
    assert h.client.get(h.path).status_code == 422


def test_required_specs_are_read_in_one_batch_for_non_pilot_category(db):
    from sqlalchemy import event
    db.add(Category(code='router',name='路由器'))
    db.add(MetadataSpec(category_code='router',spec_name='速率',spec_type='数值型',required=1))
    models=[ModelRecord(category_code='router',brand_code='B',model_code=f'R{i}',status='active') for i in range(80)]
    db.add_all(models);db.flush()
    db.add(ModelSpec(model_id=models[0].id,spec_name='速率',spec_value='3000'));db.commit()
    model_ids=[m.id for m in models]
    statements=[]
    def capture(conn,cursor,statement,parameters,context,executemany): statements.append(statement.lower())
    event.listen(db.bind,'before_cursor_execute',capture)
    try: states=model_spec_states(db,models)
    finally: event.remove(db.bind,'before_cursor_execute',capture)
    assert states[model_ids[0]]['attributes_complete'] is True
    assert all(not states[id]['attributes_complete'] for id in model_ids[1:])
    assert len(statements)==2


@pytest.mark.parametrize('change', ['disabled', 'category'])
def test_review_export_rejects_model_no_longer_valid_for_task(harness, change):
    h = harness
    select(h, h.rows[:1])
    model = h.db.get(ModelRecord,h.model)
    if change == 'disabled': model.status = 'disabled'
    else: model.category_code = 'projector'
    h.db.commit()
    result = h.client.post(h.path+'/export',json={'groups':[group(h)]})
    assert result.status_code == 409
    assert h.db.query(ModelReviewBatch).count() == 0
    assert h.db.get(MatchResult,h.rows[0]).match_status == 'model_pending'


def test_legacy_export_with_disabled_complete_model_cannot_be_approved(harness):
    h = harness
    h.db.add_all([ModelSpec(model_id=h.model,spec_name='尺寸',spec_value='11'),ModelSpec(model_id=h.model,spec_name='屏幕',spec_value='LCD')]);h.db.commit()
    h.client.post(h.path+'/assign',json={'groups':[group(h,'pending',-h.rows[0])],'model_id':h.model})
    exported = h.client.post(h.path+'/export',json={'groups':[group(h)]})
    model = h.db.get(ModelRecord,h.model);model.status='disabled';h.db.commit()
    batch = h.db.get(ModelReviewBatch,exported.headers['x-review-batch'])
    # Represents an export made by an older version after the model was disabled.
    batch.snapshot = {**batch.snapshot,'models':{str(model.id):spec_version(h.db,model)}};h.db.commit()
    result = h.client.post(h.path+'/approve',json={'batch_id':batch.id})
    assert result.status_code == 409
    assert h.db.query(ItemUrlMapping).count() == 0
    assert h.db.get(MatchResult,h.rows[0]).match_status == 'model_pending'
