"""Bulk coefficient and correction import tests."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import match_api
from app.api.match_api import router
from app.core.auth_deps import get_current_user
from app.models.database import Base, get_db
from app.models.schemas import (
    Category,
    CleanJobRecord,
    MatchResult,
    ModelRecord,
    RawDataRecord,
    UploadFileRecord,
)


class DummyUser:
    id = 1
    is_admin = 1
    permissions = []
    category_permissions = []


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: (lambda: None)()
    # Provide a real session per request.
    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: DummyUser()
    monkeypatch.setattr(match_api, "audit_price", lambda *args, **kwargs: {"audited": 0})
    test_client = TestClient(app)
    test_client.Session = Session
    return test_client


def _seed(client, price=100):
    with client.Session() as db:
        db.add(Category(code="headphone", name="耳机"))
        db.add(ModelRecord(brand_code="BOSE", model_code="SB900", category_code="headphone", brand_name="Bose", model_name="Soundbar"))
        upload = UploadFileRecord(filename="test.xlsx", platform="jd", row_count=1, status="done")
        db.add(upload)
        db.flush()
        job = CleanJobRecord(file_ids=[upload.id], status="reviewing", category_code="headphone")
        db.add(job)
        db.flush()
        raw = RawDataRecord(
            file_id=upload.id, platform="jd", month=202609, item_id="item-1",
            item_url="https://item.jd.com/item-1.html",
            item_name="Original name", price=price, sales_qty=10, sales_amount=1000,
        )
        db.add(raw)
        db.flush()
        model = db.query(ModelRecord).filter_by(model_code="SB900").one()
        match = MatchResult(
            clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id,
            match_status="matched", matched_by="auto", match_source="s1",
            adjusted_price=110,
        )
        db.add(match)
        db.commit()
        return job.id, match.id


def test_bulk_sales_coefficient(client):
    job_id, match_id = _seed(client)
    res = client.post("/api/match/reviewed/bulk-coefficient", json={
        "clean_job_id": job_id, "tab": "all", "target": "sales", "coefficient": 1.1,
    })
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 1
    with client.Session() as db:
        assert float(db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient) == 1.1


def test_bulk_sales_coefficient_skips_only_rows_over_integer_storage_limit(client):
    job_id, match_id = _seed(client)
    res = client.post("/api/match/reviewed/bulk-coefficient", json={
        "clean_job_id": job_id, "tab": "all", "target": "sales", "coefficient": 214748364.8,
    })
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 0
    assert res.json()["skipped_sales_limit_count"] == 1
    with client.Session() as db:
        assert db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient is None


def test_bulk_price_coefficient(client):
    job_id, match_id = _seed(client, price=100)
    res = client.post("/api/match/reviewed/bulk-coefficient", json={
        "clean_job_id": job_id, "tab": "all", "target": "price", "coefficient": 0.9,
    })
    assert res.status_code == 200, res.text
    with client.Session() as db:
        assert float(db.query(MatchResult).filter_by(id=match_id).one().adjusted_price) == 90.0


def test_bulk_sales_coefficient_respects_excluded_ids(client):
    job_id, first_match_id = _seed(client)
    with client.Session() as db:
        job = db.query(CleanJobRecord).filter_by(id=job_id).one()
        upload = db.query(UploadFileRecord).first()
        model = db.query(ModelRecord).filter_by(model_code="SB900").one()
        raw = RawDataRecord(
            file_id=upload.id, platform="jd", month=202609, item_id="item-2",
            item_name="Second name", price=50, sales_qty=5, sales_amount=250,
        )
        db.add(raw)
        db.flush()
        second = MatchResult(
            clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id,
            match_status="matched", matched_by="auto", match_source="s1",
        )
        db.add(second)
        db.commit()
        second_match_id = second.id

    res = client.post("/api/match/reviewed/bulk-coefficient", json={
        "clean_job_id": job_id, "tab": "all", "target": "sales",
        "coefficient": 1.2, "exclude_ids": [first_match_id],
    })
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 1
    with client.Session() as db:
        assert db.query(MatchResult).filter_by(id=first_match_id).one().sales_coefficient is None
        assert float(db.query(MatchResult).filter_by(id=second_match_id).one().sales_coefficient) == 1.2


def _xlsx_bytes(rows):
    import io
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def test_export_reviewed_matches_includes_category(client):
    import io
    from openpyxl import load_workbook

    job_id, _match_id = _seed(client)
    res = client.get("/api/match/reviewed/export", params={"clean_job_id": job_id})
    assert res.status_code == 200, res.text
    workbook = load_workbook(io.BytesIO(res.content))
    sheet = workbook["匹配结果"]
    headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
    assert "品类" in headers
    assert "调整后价格" in headers
    values = [cell.value for cell in next(sheet.iter_rows(min_row=2, max_row=2))]
    row = dict(zip(headers, values))
    assert row["品类"] == "耳机"
    assert row["商品ID"] == "item-1"


@pytest.mark.parametrize("brand_name,expected", [
    (None, "明基"), ("", "明基"), (" \t", "明基"), ("明基（BenQ）", "明基（BenQ）"),
])
@pytest.mark.parametrize("category", ["projector", "headphone"])
@pytest.mark.parametrize("status,tab", [
    ("matched", "pending_review"), ("url_matched", "pending_review"), ("confirmed", "confirmed"),
])
def test_reviewed_export_brand_falls_back_to_model_brand_code(client, brand_name, expected, category, status, tab):
    """存量型号可只有品牌码；三个匹配状态和各品类下载均不能漏掉已知品牌。"""
    import io
    from openpyxl import load_workbook

    job_id, match_id = _seed(client)
    with client.Session() as db:
        model = db.query(ModelRecord).one()
        model.category_code = category
        model.brand_code = "明基"
        model.brand_name = brand_name
        match = db.get(MatchResult, match_id)
        match.match_status = status
        match.match_source = "manual" if status == "confirmed" else "s0"
        db.commit()

    res = client.get("/api/match/reviewed/export", params={
        "clean_job_id": job_id, "category_code": category, "tab": tab,
    })
    assert res.status_code == 200, res.text
    rows = list(load_workbook(io.BytesIO(res.content))["匹配结果"].values)
    assert len(rows) == 2
    row = dict(zip(rows[0], rows[1]))
    assert row["入库品牌"] == expected
    assert row["匹配型号"] == "SB900"
    assert row["调整后价格"] == 110
    with client.Session() as db:
        assert db.query(ModelRecord).one().brand_name == brand_name


def test_reviewed_export_without_model_does_not_guess_brand_from_raw(client):
    job_id, match_id = _seed(client)
    with client.Session() as db:
        db.get(MatchResult, match_id).model_id = None
        db.query(RawDataRecord).one().brand_raw = "未核实原品牌"
        db.commit()
    res = client.get("/api/match/reviewed/export", params={"clean_job_id": job_id})
    assert res.status_code == 409, res.text
    assert "型号失效" in res.json()["detail"]
    with client.Session() as db:
        assert db.get(MatchResult, match_id).model_id is None
        assert db.query(RawDataRecord).one().brand_raw == "未核实原品牌"


def test_bulk_update_by_url_recalculates_coefficients(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量", "价格"],
        ["https://item.jd.com/item-1.html", 25, 88.5],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 1
    assert body["skipped_rows"] == 0
    assert body["updated_items_total"] == 1
    detail = body["updated_items"][0]
    assert detail["item_id"] == "item-1"
    assert detail["item_url"] == "https://item.jd.com/item-1.html"
    assert detail["sales_coefficient"] == 2.5
    assert detail["adjusted_price"] == 88.5
    assert detail["adjusted_sales_qty"] == 25
    with client.Session() as db:
        match = db.query(MatchResult).filter_by(id=match_id).one()
        assert float(match.sales_coefficient) == 2.5
        assert float(match.adjusted_price) == 88.5


def test_bulk_update_by_url_accepts_coefficient_above_previous_fixed_cap(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/item-1.html", 15000],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 1
    assert res.json()["errors"] == []
    with client.Session() as db:
        assert float(db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient) == 1500


def test_bulk_update_by_url_shows_overflow_row_and_does_not_apply_it(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/item-1.html", 2147483648],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url/preview",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 0
    assert body["skipped_rows"] == 1
    assert body["failed_items_total"] == 1
    failure = body["failed_items"][0]
    assert failure["upload_row_no"] == 2
    assert failure["item_id"] == "item-1"
    assert failure["item_name"] == "Original name"
    assert failure["requested_sales_qty"] == 2147483648
    assert failure["base_sales_qty"] == 10
    assert failure["calculated_sales_coefficient"] > 999.9999
    assert "数据库可保存范围" in failure["reason"]
    with client.Session() as db:
        assert db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient is None
    confirmed = client.post(
        "/api/match/reviewed/bulk-update-by-url/confirm",
        json={"preview_id": body["preview_id"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["skipped_rows"] == 1
    assert confirmed.json()["failed_items_total"] == 1
    assert confirmed.json()["updated_count"] == 0


def test_bulk_update_by_url_reports_missing_url(client):
    job_id, _match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/not-found.html", 1],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 0
    assert body["skipped_rows"] == 1
    assert body["errors"]
    assert body["failed_items_total"] == 1
    assert body["failed_items"][0]["item_url"] == "https://item.jd.com/not-found.html"
    assert body["failed_items"][0]["reason"] == "未找到该链接对应的匹配结果"
    assert body["updated_items"] == []
    assert body["updated_items_total"] == 0


def test_bulk_update_by_url_zero_base_reports_actionable_row_without_writes(client):
    job_id, match_id = _seed(client)
    with client.Session() as db:
        raw = db.query(RawDataRecord).filter_by(item_id="item-1").one()
        raw.sales_qty = 0
        db.commit()
    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/item-1.html", 25],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url/preview",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 0
    assert body["skipped_rows"] == 1
    failure = body["failed_items"][0]
    assert failure["item_id"] == "item-1"
    assert failure["item_name"] == "Original name"
    assert failure["base_sales_qty"] == 0
    assert failure["reason"] == "原销量为空或为 0，无法计算销量系数"
    with client.Session() as db:
        assert db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient is None


def test_bulk_update_template_download(client):
    res = client.get("/api/match/reviewed/bulk-update-template")
    assert res.status_code == 200
    assert res.content[:2] == b"PK"


def test_bulk_update_by_url_falls_back_to_item_id(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/item-1.html?spm=tracking", 12],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url",
        data={"clean_job_id": str(job_id)},
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["updated_count"] == 1
    with client.Session() as db:
        assert float(db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient) == 1.2


def test_bulk_update_by_url_updates_all_matching_results(client):
    job_id, first_match_id = _seed(client)
    with client.Session() as db:
        raw = db.query(RawDataRecord).filter_by(item_id="item-1").one()
        second_job = CleanJobRecord(file_ids=[raw.file_id], status="reviewing", category_code="headphone")
        db.add(second_job)
        db.flush()
        second_match = MatchResult(
            clean_job_id=second_job.id, raw_data_id=raw.id,
            model_id=db.query(ModelRecord).filter_by(model_code="SB900").one().id,
            match_status="matched", matched_by="auto", match_source="s1",
        )
        db.add(second_match)
        db.commit()
        second_match_id = second_match.id

    content = _xlsx_bytes([
        ["商品链接", "销量"],
        ["https://item.jd.com/item-1.html", 20],
    ])
    res = client.post(
        "/api/match/reviewed/bulk-update-by-url",
        files={"file": ("bulk.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["updated_count"] == 2
    assert body["updated_items_total"] == 2
    assert {item["match_result_id"] for item in body["updated_items"]} == {first_match_id, second_match_id}
    with client.Session() as db:
        for match_id in (first_match_id, second_match_id):
            assert float(db.query(MatchResult).filter_by(id=match_id).one().sales_coefficient) == 2.0


def test_export_reviewed_matches_filters_by_month(client):
    import io
    from openpyxl import load_workbook

    job_id, _match_id = _seed(client)
    with client.Session() as db:
        upload = db.query(UploadFileRecord).first()
        model = db.query(ModelRecord).filter_by(model_code="SB900").one()
        raw = RawDataRecord(
            file_id=upload.id, platform="jd", month=202610, item_id="item-2",
            item_url="https://item.jd.com/item-2.html",
            item_name="Second name", price=50, sales_qty=5, sales_amount=250,
        )
        db.add(raw)
        db.flush()
        db.add(MatchResult(
            clean_job_id=job_id, raw_data_id=raw.id, model_id=model.id,
            match_status="matched", matched_by="auto", match_source="s1",
        ))
        db.commit()

    res = client.get("/api/match/reviewed/export", params={"month": 202610})
    assert res.status_code == 200, res.text
    workbook = load_workbook(io.BytesIO(res.content))
    rows = list(workbook["匹配结果"].iter_rows(values_only=True))
    headers = list(rows[0])
    ids = [row[headers.index("商品ID")] for row in rows[1:]]
    assert ids == ["item-2"]


def test_tiktok_range_price_is_skipped_without_changing_other_prices(client):
    job_id, match_id = _seed(client, price=100)
    with client.Session() as db:
        first = db.query(RawDataRecord).one()
        first.platform = 'tiktok'
        first.price_raw = 'RM100.00'
        second = RawDataRecord(file_id=first.file_id, platform='tiktok', month=202609,
            item_id='TK-RANGE', item_name='Range', price=None, price_raw='RM118.12 - 199.83',
            sales_qty=10, sales_amount=1000)
        db.add(second); db.flush()
        original = db.get(MatchResult, match_id)
        db.add(MatchResult(clean_job_id=job_id, raw_data_id=second.id, model_id=original.model_id,
            match_status='matched', matched_by='auto', adjusted_price=None))
        db.commit()
    response = client.post('/api/match/reviewed/bulk-coefficient', json={
        'clean_job_id':job_id, 'tab':'all', 'target':'price', 'coefficient':1.1})
    assert response.status_code == 200, response.text
    assert response.json() == {'updated_count':1, 'skipped_range_count':1}
    with client.Session() as db:
        assert float(db.get(MatchResult, match_id).adjusted_price) == 110
        other = db.query(MatchResult).filter(MatchResult.id != match_id).one()
        assert other.adjusted_price is None


def test_sales_partial_update_persists_price_and_counts_failure_once(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([
        ["商品链接", "销量", "价格"],
        ["https://item.jd.com/item-1.html", 2147483648, 95],
    ])
    path = "/api/match/reviewed/bulk-update-by-url"
    preview = client.post(path + "/preview", data={"clean_job_id": job_id},
                          files={"file": ("test.xlsx", content)}).json()
    with client.Session() as db:
        assert db.get(MatchResult, match_id).adjusted_price == 110
    confirm = client.post(path + "/confirm", json={"preview_id": preview["preview_id"]}).json()
    for result in (preview, confirm):
        assert result["skipped_rows"] == 0
        assert result["updated_count"] == result["failed_items_total"] == 1
        assert result["failed_items"][0]["applied_field"] == "price"
    with client.Session() as db:
        match = db.get(MatchResult, match_id)
        assert match.adjusted_price == 95
        assert match.sales_coefficient is None


def test_sales_upload_negative_base_and_nonfinite_input(client):
    job_id, match_id = _seed(client)
    with client.Session() as db:
        db.get(RawDataRecord, db.get(MatchResult, match_id).raw_data_id).sales_qty = -1
        db.commit()
    csv = "商品链接,销量\nhttps://item.jd.com/item-1.html,25\nhttps://item.jd.com/item-1.html,1e999\n"
    response = client.post("/api/match/reviewed/bulk-update-by-url",
                           data={"clean_job_id": job_id}, files={"file": ("test.csv", csv.encode())})
    assert response.status_code == 200
    assert response.json()["skipped_rows"] == 2
    assert "基数为负" in response.json()["failed_items"][0]["reason"]
    with client.Session() as db:
        assert db.get(MatchResult, match_id).sales_coefficient is None


def test_sales_bulk_and_upload_respect_access_on_preview_and_confirm(client, monkeypatch):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([["商品链接", "销量"], ["https://item.jd.com/item-1.html", 25000]])
    path = "/api/match/reviewed/bulk-update-by-url"
    def preview():
        return client.post(path + "/preview", data={"clean_job_id": job_id},
                           files={"file": ("test.xlsx", content)}).json()
    initial = preview()
    assert initial["updated_count"] == 1
    monkeypatch.setattr(DummyUser, "is_admin", 0)
    monkeypatch.setattr(DummyUser, "category_permissions", ["other"])
    for result in (preview(), client.post(path + "/confirm", json={"preview_id": initial["preview_id"]}).json()):
        assert result["updated_count"] == 0
        assert result["failed_items"][0]["item_name"] is None
    assert client.post("/api/match/reviewed/bulk-coefficient", json={
        "clean_job_id": job_id, "target": "sales", "coefficient": 1500,
    }).json()["updated_count"] == 0
    with client.Session() as db:
        assert db.get(MatchResult, match_id).sales_coefficient is None


def test_sales_failed_row_after_first_500_does_not_get_hidden(client):
    job_id, match_id = _seed(client)
    content = _xlsx_bytes([["商品链接", "销量"]] +
                          [["https://item.jd.com/item-1.html", 15000]] * 574 +
                          [["https://item.jd.com/item-1.html", 2147483648]])
    result = client.post("/api/match/reviewed/bulk-update-by-url/preview",
                         data={"clean_job_id": job_id}, files={"file": ("test.xlsx", content)}).json()
    assert result["failed_items_total"] == 1
    assert result["failed_items"][0]["upload_row_no"] == 576
    assert result["failed_items"][0]["match_result_id"] == match_id
    assert result["updated_count"] == 1
    assert result["updated_items"][0]["sales_coefficient"] == 1500


def test_upload_invalid_cells_preserved_on_confirm_and_counted_with_physical_rows(client):
    job, match_id = _seed(client)
    url = 'https://item.jd.com/item-1.html'
    csv = (f'商品链接,销量,价格\n{url},15000,\n\n{url},abc,8\n,5,\n{url},NaN,\n'
           f'{url},1e999,\n{url},,\n{url},-1,abc\n{url},1,100000000\n{url},2147483648,100000000\n')
    path = '/api/match/reviewed/bulk-update-by-url'
    before = client.post(path + '/preview', data={'clean_job_id': job},
                         files={'file': ('rows.csv', csv.encode())}).json()
    after = client.post(path + '/confirm', json={'preview_id': before['preview_id']}).json()
    assert before['failed_items'] == after['failed_items']
    assert after['rows'] == 9 and after['skipped_rows'] == 7
    issues = after['failed_items']
    assert [x['upload_row_no'] for x in issues] == list(range(4, 12))
    assert issues[0]['item_name'] == 'Original name'
    assert issues[0]['requested_sales_qty'] == 'abc' and issues[0]['requested_price'] == '8'
    assert issues[1]['item_url'] is None and '链接为空' in issues[1]['reason']
    assert [r['requested_sales_qty'] for r in issues[2:4]] == ['NaN', '1e999']
    assert '均为空' in issues[4]['reason']
    assert '销量不能为负' in issues[5]['reason'] and '价格不是有效数字' in issues[5]['reason']
    assert issues[6]['applied_field'] == 'sales'
    assert '销量' in issues[7]['reason'] and '价格' in issues[7]['reason']
    with client.Session() as db:
        match = db.get(MatchResult, match_id)
        assert match.adjusted_price == 110 and float(match.sales_coefficient) == 0.1


def test_upload_all_invalid_and_over_500_errors(client):
    job, _ = _seed(client)
    content = '商品链接,销量\n' + 'https://item.jd.com/item-1.html,bad\n' * 575
    res = client.post('/api/match/reviewed/bulk-update-by-url/preview',
                      data={'clean_job_id': job}, files={'file': ('bad.csv', content.encode())}).json()
    assert res['preview_id'] is None and res['updated_count'] == 0
    assert res['rows'] == res['skipped_rows'] == len(res['failed_items']) == 575
    assert res['failed_items'][-1]['upload_row_no'] == 576


def test_upload_corrected_bases_and_user_bound_preview(client, monkeypatch):
    from app.models.schemas import CleanedDataRecord
    job, mid = _seed(client)
    with client.Session() as db:
        raw = db.get(MatchResult, mid).raw_data_id
        db.add(CleanedDataRecord(clean_job_id=job, raw_data_id=raw,
                                 corrected_sales_qty=5, corrected_sales_amount=1000000000))
        db.commit()
    path = '/api/match/reviewed/bulk-update-by-url'
    data = '商品链接,销量\nhttps://item.jd.com/item-1.html,7500\n'
    def preview(**scope):
        return client.post(path + '/preview', data=scope, files={'file': ('test.csv', data.encode())}).json()
    assert preview(month=202611)['matched_urls'] == 0
    assert preview(clean_job_id=job+1)['matched_urls'] == 0
    issue = preview(month=202609)['failed_items'][0]
    assert issue['base_sales_qty'] == 5 and issue['calculated_sales_coefficient'] == 1500
    assert '调整后销售额 1500000000000.00' in issue['reason']
    with client.Session() as db:
        db.query(CleanedDataRecord).one().corrected_sales_amount = 5
        db.commit()
    token = {'preview_id': preview(clean_job_id=job)['preview_id']}
    with monkeypatch.context() as m:
        m.setattr(DummyUser, 'id', 2)
        assert client.post(path + '/confirm', json=token).status_code == 403
    assert client.post(path + '/confirm', json=token).json()['updated_items'][0]['adjusted_sales_qty'] == 7500
    assert client.post(path + '/confirm', json=token).status_code == 404
    with client.Session() as db:
        assert db.get(MatchResult, mid).sales_coefficient == 1500


def test_storage_boundary_and_price_coefficient_unchanged(client):
    from decimal import Decimal
    job, _ = _seed(client)
    assert match_api._sales_adjustment_error(1, 1, Decimal('999999999999.99')) is None
    assert '销售额' in match_api._sales_adjustment_error(1, 1, Decimal('1000000000000'))
    for target, value in [('price', 1000), ('sales', -0.00001), ('sales', 10000000000)]:
        res = client.post('/api/match/reviewed/bulk-coefficient',
                          json={'clean_job_id': job, 'target': target, 'coefficient': value})
        assert res.status_code == 400
