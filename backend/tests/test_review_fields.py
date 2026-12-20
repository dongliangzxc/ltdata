"""Intersections must be identical in the paged list, totals and filter-mode writes."""
import json
import pytest

from app.models.schemas import (
    BrandRecord, CleanedDataRecord, MatchResult, MatchResultCandidate, ModelRecord, RawDataRecord,
)
from tests.test_clean_api import _make_client
from tests.test_match_api import DummyUser, match_client
from tests.test_match_series_filter import series_rows
from tests.test_match_search_counts import count_rows
from tests.test_filtered_items_sort import archive
from tests.test_filtered_reason import reasons


def params(**values):
    return {"search_filters": json.dumps(values, ensure_ascii=False)}


@pytest.mark.parametrize("status", [
    "pending", "text_only", "disputed", "matched", "confirmed", "ai_confirmed",
    "model_pending", "attrs_pending", "excluded", "ignored", "invalid_model",
])
def test_all_queues_multiple_terms_per_field(db, match_client, series_rows, status):
    jobs, models, rows, _ = series_rows
    base = f"/api/match/{jobs[0].id}"
    fields = params(item_name="标题 其他", brand_raw="华为，sony", series="alpha", model_code="SAME")
    res = match_client.get(base + "/pending", params=dict(fields, status=status)).json()
    expected = [r.id for r in rows if r.model_id == models[0].id and
                (r.match_status == status or (status == "matched" and r.match_status == "url_matched"))]
    assert [r["id"] for r in res["items"]] == expected
    assert (res["total"], res["total_sales_qty"]) == (len(expected), len(expected)*10)
    totals = match_client.get(base + "/summary", params=fields).json()
    assert (totals["total"], totals["total_sales_qty"]) == (11, 110)


def test_seven_fields_and_each_constraint(db, match_client, count_rows):
    jobs, _, rows = count_rows
    raw = db.get(RawDataRecord, rows[0].raw_data_id)
    raw.item_id = "0012345678901234567890%_/"
    db.add(BrandRecord(brand_code="QA", brand_name="测试品牌", status="active"))
    db.commit()
    base = f"/api/match/{jobs[0].id}"
    values = dict(item_id=raw.item_id, item_name="雷鸟，其他", brand_raw="SONY", brand_code="测试品牌",
                  model_code="a", series="alpha", shop_name="店铺")
    for field in [None, *values]:
        query = params(**(values if not field else {**values, field: "无此记录"}))
        for endpoint in ["pending", "summary", "batch-confirm/preview"]:
            r = match_client.get(base + "/" + endpoint, params=dict(query, tab="text_only", status="text_only"))
            assert r.status_code == 200, r.text
            assert r.json()["total_valid" if endpoint.endswith("preview") else "total"] == int(not field)
    assert match_client.get(base + "/summary", params=params(item_name="，；", brand_raw="Sony")).json()["total"] == 2


@pytest.mark.parametrize("invalid", ["{", "null", "[]", "{}", '{"reason_keyword":"a"}', '{"series":[1]}'])
def test_invalid_conditions_rejected_before_batch(match_client, count_rows, invalid):
    jobs, models, rows = count_rows
    base = f"/api/match/{jobs[0].id}"
    query = dict(tab="text_only", search_filters=invalid)
    for endpoint in ["pending", "summary", "batch-confirm/preview"]:
        assert match_client.get(base + "/" + endpoint, params=query).status_code == 422
    for action in ["confirm", "ignore", "exclude"]:
        res = match_client.post(base + "/batch-" + action, json=dict(mode="filter", filter=query, model_id=models[0].id))
        assert res.status_code == 422
    assert all(r.match_status == "text_only" for r in rows)


@pytest.mark.parametrize("action,after", [("batch-ignore", "ignored"), ("batch-exclude", "excluded"),
    ("batch-restore", "pending"), ("batch-confirm", "confirmed"), ("white-label-classify", "confirmed")])
def test_intersection_batch_changes_only_target(db, match_client, count_rows, action, after):
    jobs, models, rows = count_rows
    tab = "ignored" if action == "batch-restore" else "pending"
    placeholder = ModelRecord(category_code="camera", brand_code="OTHER", model_code="other", status="active")
    db.add(placeholder)
    for row in rows:
        row.match_status = tab
        row.prev_match_status = "pending"
        row.brand_identified = 1
    db.add(MatchResultCandidate(match_result_id=rows[0].id, model_id=models[0].id, rank=1,
                                score=90, match_source="white_label"))
    db.commit()
    base = f"/api/match/{jobs[0].id}"
    query = dict(params(brand_raw="sony", shop_name="店铺"), tab=tab, price_max=0, sales_min=10, sales_max=10,
                 sort_by="item_name_desc")
    if tab == "pending":
        query["white_label"] = 1
        for boundary, expected in [(9, 0), (10, 1)]:
            q = dict(query, sales_max=boundary)
            assert match_client.get(base + "/pending", params=q).json()["total"] == expected
            assert match_client.get(base + "/batch-confirm/preview", params=q).json()["total_valid"] == expected
    else:
        query.update(params(brand_raw="sony", item_name="雷鸟"))
    model = placeholder if action == "white-label-classify" else models[1]
    result = match_client.post(base + "/" + action, json=dict(mode="filter", filter=query, model_id=model.id))
    assert result.status_code == 200, result.text
    db.expire_all()
    assert [db.get(MatchResult, r.id).match_status for r in rows] == [after, tab, tab], result.text


def test_archive_four_fields_and_bounds(reasons, db):
    client, jobs, items = reasons
    db.get(RawDataRecord, items[0].raw_data_id).item_id = "001%_"
    db.commit()
    url = "/api/rules/filtered-items"
    q = dict(params(item_id="001%_", item_name="A B", brand_raw="brand-B"), reason_keyword=" 儿童1 ",
             clean_job_id=jobs[0].id, price_min=20, sales_max=10)
    body = client.get(url, params=q).json()
    assert [x["id"] for x in body["items"]] == [items[0].id]
    assert body["total_sales_qty"] == 10
    for extra in [dict(reason_keyword="价格"), dict(price_max=19), dict(sales_min=11), params(brand_raw="brand-A",item_name="B")]:
        assert client.get(url, params={**q, **extra}).json()["total"] == 0
    assert client.get(url, params=params(series="不支持")).status_code == 422


def test_brand_rows_keep_whole_phrases_and_model_joins(db, count_rows):
    jobs, _, rows = count_rows
    for r in rows:
        db.add(CleanedDataRecord(clean_job_id=r.clean_job_id, raw_data_id=r.raw_data_id, brand_std="人工"))
    db.get(RawDataRecord, rows[0].raw_data_id).shop_name = "旗舰 店"
    db.commit()
    url = f"/api/clean/jobs/{jobs[0].id}/brand-rows"
    client = _make_client(db)
    q = dict(item_name="商品", brand_raw="Sony", brand_code="人工", model_code="A", shop_name="旗舰 店")
    body = client.get(url, params=params(**q)).json()
    assert [x["raw_data_id"] for x in body["items"]] == [rows[0].raw_data_id]
    q["shop_name"] = "旗舰 其他"
    assert client.get(url, params=params(**q)).json()["total"] == 0


def test_limited_task_scope(match_client, count_rows):
    jobs, models, rows = count_rows
    match_client.current_user["value"] = DummyUser(category_permissions=["camera"])
    base = f"/api/match/{jobs[1].id}"
    q = dict(params(item_name="雷鸟", brand_raw="Sony"), tab="text_only")
    for endpoint in ["pending", "summary", "batch-confirm/preview"]:
        assert match_client.get(base + "/" + endpoint, params=q).status_code == 404
    assert match_client.post(base + "/batch-confirm", json=dict(mode="filter", filter=q, model_id=models[1].id)).status_code == 404
    assert rows[-1].match_status == "text_only"


def test_archive_keyword_or_and_phrase_intersection(reasons):
    client, jobs, items = reasons
    url = "/api/rules/filtered-items"
    fields = params(item_name="A B C", brand_raw="brand", matched_reason="儿童1，干扰链接库")
    q = dict(fields, clean_job_id=jobs[0].id)
    assert client.get(url, params=q).json()["total"] == 3
    q["reason_keyword"] = "价格 < 100"
    assert [r["id"] for r in client.get(url, params=q).json()["items"]] == [items[1].id]
    q["reason_keyword"] = "儿童1 价格"
    assert client.get(url, params=q).json()["total"] == 0
