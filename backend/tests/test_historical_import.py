import io
from datetime import datetime

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.historical_api import router as historical_router
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import Category, HistoricalMapping, ModelRecord


class DummyUser:
    def __init__(self, *, is_admin=0, category_permissions=None):
        self.is_admin = is_admin
        self.category_permissions = category_permissions


def _client(db, current_user=None):
    def override_db():
        yield db

    test_app = FastAPI()
    test_app.include_router(historical_router)
    test_app.dependency_overrides[get_db] = override_db
    test_app.dependency_overrides[get_current_user] = lambda: current_user or DummyUser(is_admin=1)
    return TestClient(test_app)


def _history_excel(rows: list[dict]) -> bytes:
    buffer = io.BytesIO()
    pd.DataFrame(rows).to_excel(buffer, index=False)
    buffer.seek(0)
    return buffer.getvalue()


def _history_excel_with_sheets(sheets: dict[str, list[dict]]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer) as writer:
        for sheet_name, rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer, sheet_name=sheet_name, index=False)
    buffer.seek(0)
    return buffer.getvalue()


def _seed_model(db, *, model_code="QH-001", model_name="Mini", brand_code="DJI", category_code="sports_camera"):
    model = ModelRecord(
        brand_code=brand_code,
        model_code=model_code,
        model_name=model_name,
        category_code=category_code,
    )
    db.add(model)
    db.commit()
    return model


def test_import_chinese_history_excel_persists_confirmed_detail_fields(db):
    model = _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    content = _history_excel([
        {
            "年": 2026,
            "月": 5,
            "周": "W21",
            "报告类型": "月报",
            "渠道": "电商",
            "商场": "TMALL",
            "品类": "运动相机",
            "品牌": "大疆",
            "型号": "Mini 4 Pro",
            "品类码": "sports_camera",
            "品牌码": "DJI",
            "型号码": "DJI-MINI-4",
            "标题": "DJI Mini 4 Pro 航拍无人机",
            "销额": 12345.67,
            "销量": 12,
            "单价": 1028.81,
            "网址": "https://detail.tmall.com/item.htm?id=909868962326",
        }
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert resp.json()["created"] == 1
    assert resp.json()["updated"] == 0
    row = db.query(HistoricalMapping).one()
    assert row.id is not None
    assert row.import_batch is not None
    assert row.created_at is not None
    assert row.updated_at is not None
    assert row.model == model
    assert row.platform == "tmall"
    assert row.item_id == "909868962326"
    assert row.item_url == "https://detail.tmall.com/item.htm?id=909868962326"
    assert row.item_name == "DJI Mini 4 Pro 航拍无人机"
    assert row.item_name_norm == "DJI MINI 4 PRO 航拍无人机"
    assert row.year == 2026
    assert row.month_num == 5
    assert row.week == "W21"
    assert row.month == "2026-05"
    assert row.report_type == "月报"
    assert row.channel == "电商"
    assert row.category_name_raw == "运动相机"
    assert row.category_code_raw == "sports_camera"
    assert row.brand_raw == "大疆"
    assert row.brand_code_raw == "DJI"
    assert row.model_text == "Mini 4 Pro"
    assert row.model_code_raw == "DJI-MINI-4"
    assert row.model_id == model.id
    assert row.model_code == "DJI-MINI-4"
    assert row.category_code == "sports_camera"
    assert float(row.sales_amount) == 12345.67
    assert row.sales_qty == 12
    assert float(row.price) == 1028.81
    assert row.match_key_type == "item_id"
    assert row.raw_payload["标题"] == "DJI Mini 4 Pro 航拍无人机"


def test_import_accepts_year_month_values_in_month_column(db):
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": "2026.03", "商场": "TMALL", "标题": "小数月份", "网址": "https://detail.tmall.com/item.htm?id=301"},
        {"年": 2026, "月": "202603", "商场": "JD", "标题": "年月数字", "网址": "https://item.jd.com/302.html"},
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 2
    assert resp.json()["errors"] == []
    rows = db.query(HistoricalMapping).order_by(HistoricalMapping.item_id).all()
    assert [row.month_num for row in rows] == [3, 3]
    assert [row.month for row in rows] == ["2026-03", "2026-03"]


def test_import_preloads_model_resolution_without_per_row_model_queries(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "型号码匹配", "型号": "Mini 4 Pro", "型号码": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=101"},
        {"年": 2026, "月": 5, "商场": "JD", "标题": "型号文本按编码匹配", "型号": "QH-215", "网址": "https://item.jd.com/102.html"},
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "型号文本按名称匹配", "型号": "Mini 4 Pro", "网址": "https://detail.tmall.com/item.htm?id=103"},
    ])
    model_selects = []

    def track_model_selects(conn, cursor, statement, parameters, context, executemany):
        if "FROM models" in statement and statement.lstrip().upper().startswith("SELECT"):
            model_selects.append(statement)

    event.listen(db.bind, "before_cursor_execute", track_model_selects)
    try:
        resp = client.post(
            "/api/historical/import",
            files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    finally:
        event.remove(db.bind, "before_cursor_execute", track_model_selects)

    assert resp.status_code == 200
    assert resp.json()["success"] == 3
    assert resp.json()["errors"] == []
    assert len(model_selects) == 2


def test_import_merges_duplicate_keys_in_same_file_with_sales_sum_and_note(db):
    client = _client(db)
    content = _history_excel([
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "重复商品",
            "网址": "https://item.jd.com/10001.html",
            "销量": 2,
            "销额": 20,
        },
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "重复商品",
            "网址": "https://item.jd.com/10001.html",
            "销量": 3,
            "销额": 30,
        },
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 2
    assert data["created"] == 1
    assert data["updated"] == 0
    row = db.query(HistoricalMapping).one()
    assert row.sales_qty == 5
    assert float(row.sales_amount) == 50
    assert row.raw_payload["_merge_note"] == "同一导入批次内发现 2 条相同历史键记录，销量和销额已累加"
    assert row.raw_payload["_merged_rows"] == [2, 3]



def test_import_preloads_existing_history_without_per_row_history_queries(db):
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品1", "网址": "https://detail.tmall.com/item.htm?id=201"},
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品2", "网址": "https://detail.tmall.com/item.htm?id=202"},
        {"年": 2026, "月": 5, "商场": "JD", "标题": "商品3", "网址": "https://item.jd.com/203.html"},
    ])
    history_selects = []

    def track_history_selects(conn, cursor, statement, parameters, context, executemany):
        if "FROM historical_mappings" in statement and statement.lstrip().upper().startswith("SELECT"):
            history_selects.append(statement)

    event.listen(db.bind, "before_cursor_execute", track_history_selects)
    try:
        resp = client.post(
            "/api/historical/import",
            files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
    finally:
        event.remove(db.bind, "before_cursor_execute", track_history_selects)

    assert resp.status_code == 200
    assert resp.json()["success"] == 3
    assert resp.json()["errors"] == []
    assert len(history_selects) <= 1


def test_headers_detects_detail_sheet_and_maps_door_lock_aliases(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="door_lock", name="智能门锁"))
    db.commit()
    client = _client(db)
    content = _history_excel_with_sheets({
        "Sheet2": [{"Unnamed: 0": "汇总", "Unnamed: 1": 1}],
        "Sheet1": [{
            "年度": 2026,
            "月度": 4,
            "平台": "京东",
            "渠道类型": "线上",
            "宝贝名称": "门锁 商品",
            "宝贝链接": "https://item.jd.com/300001.html",
            "品牌": "品牌A",
            "机型": "Lock A",
            "成交价": 1999,
            "原始量": 8,
            "原始额": 15992,
        }],
    })

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("2023-2026.04门锁-传统+新兴.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["sheet_name"] == "Sheet1"
    assert data["category_code"] == "door_lock"
    assert data["mapping"]["year"] == "年度"
    assert data["mapping"]["month_num"] == "月度"
    assert data["mapping"]["platform"] == "平台"
    assert data["mapping"]["item_name"] == "宝贝名称"
    assert data["mapping"]["item_url"] == "宝贝链接"
    assert data["mapping"]["model_text"] == "机型"
    assert data["preview"][0]["商场"] == "京东"
    assert data["preview"][0]["标题"] == "门锁 商品"
    assert data["issues"] == []


def test_headers_defaults_model_to_storage_and_type_to_product_series(db):
    """平板格式：同时有「产品系列」和「机型」列时，「机型」为存储，「产品系列」为系列。

    默认映射为 型号←机型、机型/系列←产品系列；系列品类的匹配按
    「品牌 + 产品系列 + 型号码(存储)」进行（见 series 匹配逻辑）。
    """
    db.add(Category(code="tablet", name="智能平板"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026,
        "月度": "202606",
        "五大电商": "京东",
        "电商类型": "垂直电商",
        "商品名称": "宏碁平板",
        "商品网址": "https://item.jd.com/1001.html",
        "品牌": "宏碁",
        "产品系列": "N150",
        "机型": "16+512G",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("智能平板数据库数据-Harry.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["mapping"]["model_text"] == "机型"
    assert data["mapping"]["model_type"] == "产品系列"
    assert data["mapping"]["platform"] == "五大电商"


def test_headers_keeps_model_text_when_product_series_not_present(db):
    """只有「机型」列（门锁格式）时，仍保持「机型→型号」，不触发提升规则。"""
    db.add(Category(code="door_lock", name="门锁"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026,
        "月度": 4,
        "平台": "京东",
        "宝贝名称": "门锁 商品",
        "品牌": "品牌A",
        "机型": "Lock A",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("2023-2026.04门锁-传统+新兴.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["mapping"]["model_text"] == "机型"


def test_confirm_imports_router_format_with_model_type(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": 1,
        "平台": "京东",
        "渠道类型": "线上",
        "商品名称": "路由器 商品",
        "商品网址": "https://item.jd.com/400001.html",
        "品牌": "品牌B",
        "产品系列": "Router B",
        "品牌产品系列": "品牌BRouter B",
        "单价": 299,
        "销量": 3,
        "销额": 897,
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()
    assert preview["mapping"]["model_text"] == "品牌产品系列"
    assert preview["mapping"]["model_type"] == "产品系列"

    resp = client.post("/api/historical/confirm", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": preview["category_code"],
    })

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    row = db.query(HistoricalMapping).one()
    assert row.platform == "jd"
    assert row.item_id == "400001"
    assert row.category_code == "router"
    assert row.item_name == "路由器 商品"
    assert row.model_text == "品牌BRouter B"
    assert row.model_type == "Router B"
    assert row.sales_qty == 3


def test_preview_rejects_invisible_category(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))
    content = _history_excel([{
        "年": 2026,
        "月": 6,
        "商场": "JD",
        "标题": "耳机 商品",
        "品类码": "headphone",
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("耳机历史库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()

    resp = client.post("/api/historical/preview", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": "headphone",
    })

    assert resp.status_code == 403
    assert resp.json()["detail"] == "无权限访问该品类"


def test_confirm_rejects_invisible_category(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))
    content = _history_excel([{
        "年": 2026,
        "月": 6,
        "商场": "JD",
        "标题": "耳机 商品",
        "品类码": "headphone",
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("耳机历史库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()

    resp = client.post("/api/historical/confirm", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": "headphone",
    })

    assert resp.status_code == 403
    assert resp.json()["detail"] == "无权限访问该品类"
    assert db.query(HistoricalMapping).count() == 0


def test_headers_maps_notebook_time_dimension_and_requires_category_when_unresolved(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    client = _client(db)
    content = _history_excel([{
        "URL": "https://item.jd.com/500001.html",
        "品牌+系列": "Notebook C",
        "时间维度": 26.01,
        "平台": "京东",
        "商品名称": "笔记本 商品",
        "网址": "https://item.jd.com/500001.html",
        "销额": 6000,
        "销量": 2,
        "单价": 3000,
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("未知品类.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["mapping"]["month_num"] == "时间维度"
    assert data["mapping"]["model_text"] == "品牌+系列"
    assert data["preview"][0]["月"] == "1"
    assert "未识别品类" in "\n".join(data["issues"])


def test_list_history_returns_beijing_time_strings(db):
    row = HistoricalMapping(
        import_batch="batch1",
        platform="tmall",
        item_id="1001",
        item_name="商品1",
        item_name_norm="商品1",
        year=2026,
        month_num=6,
        month="2026-06",
        model_text=None,
        model_id=None,
        model_code=None,
        category_code="monitor",
        match_key_type="item_id",
        raw_payload={"标题": "商品1"},
        created_at=datetime(2026, 6, 1, 1, 2, 3),
        updated_at=datetime(2026, 6, 1, 1, 2, 3),
    )
    db.add(row)
    db.commit()
    client = _client(db)

    batch_resp = client.get("/api/historical/batches")
    mapping_resp = client.get("/api/historical/mappings")

    assert batch_resp.status_code == 200
    assert mapping_resp.status_code == 200
    assert batch_resp.json()[0]["updated_at"] == "2026-06-01 09:02:03"
    assert mapping_resp.json()["items"][0]["updated_at"] == "2026-06-01 09:02:03"


def test_list_history_filters_mappings_by_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
        HistoricalMapping(
            import_batch="batch-tv",
            platform="jd",
            item_id="tv-item",
            item_name="电视商品",
            item_name_norm="电视商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="TV",
            model_text="TV-1",
            model_code="TV-1",
            match_key_type="manual",
            raw_payload={"标题": "电视商品"},
        ),
        HistoricalMapping(
            import_batch="batch-headphone",
            platform="jd",
            item_id="headphone-item",
            item_name="耳机商品",
            item_name_norm="耳机商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="headphone",
            model_text="HP-1",
            model_code="HP-1",
            match_key_type="manual",
            raw_payload={"标题": "耳机商品"},
        ),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.get("/api/historical/mappings")

    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert [item["item_id"] for item in data["items"]] == ["tv-item"]


def test_list_history_filters_batches_by_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
        HistoricalMapping(
            import_batch="batch-tv",
            platform="jd",
            item_id="tv-item",
            item_name="电视商品",
            item_name_norm="电视商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="TV",
            match_key_type="manual",
            raw_payload={"标题": "电视商品"},
        ),
        HistoricalMapping(
            import_batch="batch-headphone",
            platform="jd",
            item_id="headphone-item",
            item_name="耳机商品",
            item_name_norm="耳机商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="headphone",
            match_key_type="manual",
            raw_payload={"标题": "耳机商品"},
        ),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.get("/api/historical/batches")

    assert resp.status_code == 200
    assert [item["batch"] for item in resp.json()] == ["batch-tv"]


def test_export_history_batch_returns_excel(db):
    model = _seed_model(db, model_code="TV-1", model_name="电视型号", brand_code="TV")
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        HistoricalMapping(
            import_batch="batch-tv",
            platform="jd",
            item_id="tv-item",
            item_name="电视商品",
            item_name_norm="电视商品",
            year=2026,
            month_num=6,
            month="2026-06",
            week="W23",
            category_code="TV",
            model_text="电视型号",
            model_type="电视系列",
            model_code="TV-1",
            model_id=model.id,
            sales_qty=10,
            price=100.5,
            sales_amount=1005,
            match_key_type="manual",
            raw_payload={"标题": "电视商品"},
        ),
        HistoricalMapping(
            import_batch="batch-headphone",
            platform="jd",
            item_id="hp-item",
            item_name="耳机商品",
            item_name_norm="耳机商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="headphone",
            match_key_type="manual",
            raw_payload={"标题": "耳机商品"},
        ),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.get("/api/historical/export", params={"import_batch": "batch-tv"})

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "batch-tv" in resp.headers["content-disposition"]
    df = pd.read_excel(io.BytesIO(resp.content))
    assert list(df.columns)[0] == "商场/平台"
    assert len(df) == 1
    assert df.iloc[0]["商品ID"] == "tv-item"
    assert df.iloc[0]["标准型号"] == "电视型号"
    assert df.iloc[0]["机型/系列"] == "电视系列"
    assert df.iloc[0]["销量"] == 10


def test_export_history_batch_respects_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
        HistoricalMapping(
            import_batch="batch-tv",
            platform="jd",
            item_id="tv-item",
            item_name="电视商品",
            item_name_norm="电视商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="TV",
            match_key_type="manual",
            raw_payload={"标题": "电视商品"},
        ),
        HistoricalMapping(
            import_batch="batch-headphone",
            platform="jd",
            item_id="hp-item",
            item_name="耳机商品",
            item_name_norm="耳机商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="headphone",
            match_key_type="manual",
            raw_payload={"标题": "耳机商品"},
        ),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.get("/api/historical/export")

    assert resp.status_code == 200
    df = pd.read_excel(io.BytesIO(resp.content))
    assert list(df["商品ID"]) == ["tv-item"]


def test_delete_history_mapping_respects_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    row = HistoricalMapping(
        import_batch="batch-headphone",
        platform="jd",
        item_id="headphone-item",
        item_name="耳机商品",
        item_name_norm="耳机商品",
        year=2026,
        month_num=6,
        month="2026-06",
        category_code="headphone",
        match_key_type="manual",
        raw_payload={"标题": "耳机商品"},
    )
    db.add(row)
    db.commit()
    mapping_id = row.id
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.delete(f"/api/historical/mappings/{mapping_id}")

    assert resp.status_code == 404
    assert db.query(HistoricalMapping).filter(HistoricalMapping.id == mapping_id).first() is not None


def test_delete_history_batch_respects_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
        HistoricalMapping(
            import_batch="batch-headphone",
            platform="jd",
            item_id="headphone-item",
            item_name="耳机商品",
            item_name_norm="耳机商品",
            year=2026,
            month_num=6,
            month="2026-06",
            category_code="headphone",
            match_key_type="manual",
            raw_payload={"标题": "耳机商品"},
        ),
    ])
    db.commit()
    client = _client(db, DummyUser(category_permissions=["TV"]))

    resp = client.request("DELETE", "/api/historical/mappings/batch", json={"import_batch": "batch-headphone"})

    assert resp.status_code == 404
    assert db.query(HistoricalMapping).filter(HistoricalMapping.import_batch == "batch-headphone").count() == 1


def test_import_requires_platform_title_year_and_month(db):
    client = _client(db)
    content = _history_excel([{"商场": " ", "渠道": " ", "标题": " ", "型号": " ", "年": " ", "月": " "}])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("bad.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 0
    reasons = "\n".join(e["reason"] for e in data["errors"])
    assert "商场/渠道不能为空" in reasons
    assert "标题不能为空" in reasons
    assert "型号不能为空" not in reasons
    assert "年不能为空" in reasons
    assert "月不能为空" in reasons


def test_import_reads_rawdata_sheet_uses_channel_as_platform_and_allows_blank_model(db):
    db.add(Category(code="monitor", name="显示器"))
    db.commit()
    client = _client(db)
    content = _history_excel_with_sheets({
        "元数据": [{"品类码": "monitor", "规格名称": "产品细分"}],
        "rawdata": [{
            "年": 2023,
            "月": 1,
            "周": "W01",
            "报告类型": "ONLINE_M",
            "渠道": "TMALL",
            "商场": "",
            "品类": "显示器",
            "品牌": "清华同方",
            "型号": "",
            "品类码": "",
            "品牌码": "THTF",
            "型号码": "",
            "标题": "清华同方 21.5英寸液晶显示器",
            "销额": 3552,
            "销量": 4,
            "单价": 888,
            "网址": "https://detail.tmall.com/item.htm?id=15498989111",
        }],
    })

    resp = client.post(
        "/api/historical/import",
        files={"file": ("monitor.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    assert data["created"] == 1
    assert data["errors"] == []
    row = db.query(HistoricalMapping).one()
    assert row.platform == "tmall"
    assert row.item_id == "15498989111"
    assert row.model_text is None
    assert row.model_id is None
    assert row.model_code is None
    assert row.category_code == "monitor"
    assert row.brand_raw == "清华同方"
    assert row.brand_code_raw == "THTF"
    assert row.match_key_type == "item_id"


def test_import_uses_model_code_when_model_text_matches_code(db):
    model = _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "QH-215"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert db.query(HistoricalMapping).one().model_id == model.id


def test_import_uses_unique_model_name_when_code_does_not_match(db):
    model = _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "QHTF 21.5"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert db.query(HistoricalMapping).one().model_id == model.id


def test_import_uses_brand_code_to_disambiguate_duplicate_model_names(db):
    _seed_model(db, model_code="MINI-DJI", model_name="Mini", brand_code="DJI")
    target = _seed_model(db, model_code="MINI-INSTA", model_name="Mini", brand_code="INSTA")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "Mini", "品牌码": "INSTA"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert db.query(HistoricalMapping).one().model_id == target.id


def test_import_rejects_ambiguous_model_name_without_brand_code(db):
    _seed_model(db, model_code="MINI-DJI", model_name="Mini", brand_code="DJI")
    _seed_model(db, model_code="MINI-INSTA", model_name="Mini", brand_code="INSTA")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "Mini"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 0
    assert "匹配到多个型号" in data["errors"][0]["reason"]


def test_import_auto_creates_model_when_filled_model_code_not_in_library(db):
    _seed_model(db, model_code="H3-DJI", model_name="H3", brand_code="DJI")
    _seed_model(db, model_code="H3-INSTA", model_name="H3", brand_code="INSTA")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品",
        "型号": "H3", "品牌码": "ROCK", "型号码": "H3"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    assert data["errors"] == []
    model = db.query(ModelRecord).filter(ModelRecord.brand_code == "ROCK").one()
    assert model.model_code == "H3"
    assert model.model_name == "H3"
    assert db.query(HistoricalMapping).one().model_id == model.id


def test_import_auto_creates_unknown_model(db):
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "DOES-NOT-EXIST", "品牌": "品牌A"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    model = db.query(ModelRecord).one()
    assert model.brand_code == "品牌A"
    assert model.model_code == "DOES-NOT-EXIST"
    assert db.query(HistoricalMapping).one().model_id == model.id


def test_import_uses_brand_name_as_brand_code_for_ambiguous_model_code(db):
    target = _seed_model(db, model_code="SAME-CODE", model_name="Model A", brand_code="BRAND-A", category_code="router")
    _seed_model(db, model_code="SAME-CODE", model_name="Model B", brand_code="BRAND-B", category_code="router")
    client = _client(db)
    content = _history_excel([{
        "年": 2026,
        "月": 5,
        "商场": "JD",
        "标题": "无品牌码商品",
        "品牌": "BRAND-A",
        "型号码": "SAME-CODE",
        "网址": "https://item.jd.com/920001.html",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    row = db.query(HistoricalMapping).one()
    assert row.model_id == target.id
    assert row.brand_code_raw == "BRAND-A"


def test_import_auto_creates_same_model_code_for_different_brands(db):
    client = _client(db)
    content = _history_excel([
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "品牌A 商品",
            "品牌": "品牌A",
            "品牌码": "BRAND-A",
            "型号": "共享型号",
            "型号码": "SAME-CODE",
            "网址": "https://item.jd.com/900001.html",
        },
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "品牌B 商品",
            "品牌": "品牌B",
            "品牌码": "BRAND-B",
            "型号": "共享型号",
            "型号码": "SAME-CODE",
            "网址": "https://item.jd.com/900002.html",
        },
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 2
    models = {model.brand_code: model for model in db.query(ModelRecord).all()}
    assert set(models) == {"BRAND-A", "BRAND-B"}
    assert {model.model_code for model in models.values()} == {"SAME-CODE"}
    rows = {row.item_id: row for row in db.query(HistoricalMapping).all()}
    assert rows["900001"].model_id == models["BRAND-A"].id
    assert rows["900002"].model_id == models["BRAND-B"].id


def test_import_rejects_unbranded_model_code_when_batch_contains_multiple_brands(db):
    client = _client(db)
    content = _history_excel([
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "品牌A 商品",
            "品牌码": "BRAND-A",
            "型号": "共享型号",
            "型号码": "SAME-CODE",
            "网址": "https://item.jd.com/930001.html",
        },
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "无品牌商品",
            "型号码": "SAME-CODE",
            "网址": "https://item.jd.com/930002.html",
        },
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "品牌B 商品",
            "品牌码": "BRAND-B",
            "型号": "共享型号",
            "型号码": "SAME-CODE",
            "网址": "https://item.jd.com/930003.html",
        },
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 2
    assert "匹配到多个品牌" in data["errors"][0]["reason"]
    assert db.query(HistoricalMapping).filter_by(item_id="930002").count() == 0


def test_import_unknown_brand_code_does_not_auto_create_model(db):
    client = _client(db)
    content = _history_excel([{
        "年": 2026,
        "月": 5,
        "商场": "JD",
        "标题": "UNKNOWN品牌商品",
        "品牌码": "UNKNOWN",
        "型号": "X1",
        "网址": "https://item.jd.com/940001.html",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert resp.json()["errors"] == []
    assert db.query(ModelRecord).count() == 0
    row = db.query(HistoricalMapping).one()
    assert row.model_id is None
    assert row.model_code is None
    assert row.model_text == "X1"
    assert row.brand_code_raw == "UNKNOWN"


def test_import_unknown_brand_name_does_not_auto_create_model(db):
    client = _client(db)
    content = _history_excel([{
        "年": 2026,
        "月": 5,
        "商场": "JD",
        "标题": "unknown brand商品",
        "品牌": "unknown brand",
        "型号": "X2",
        "网址": "https://item.jd.com/940002.html",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert resp.json()["errors"] == []
    assert db.query(ModelRecord).count() == 0
    row = db.query(HistoricalMapping).one()
    assert row.model_id is None
    assert row.model_code is None
    assert row.model_text == "X2"
    assert row.brand_raw == "unknown brand"


def test_import_model_text_without_brand_does_not_auto_create_model(db):
    client = _client(db)
    content = _history_excel([{
        "年": 2026,
        "月": 5,
        "商场": "JD",
        "标题": "无品牌商品",
        "型号": "NO-BRAND-MODEL",
        "网址": "https://item.jd.com/910001.html",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert resp.json()["errors"] == []
    assert db.query(ModelRecord).count() == 0
    row = db.query(HistoricalMapping).one()
    assert row.model_id is None
    assert row.model_code is None
    assert row.model_text == "NO-BRAND-MODEL"


def test_import_keeps_same_title_rows_with_different_item_ids_separate(db):
    _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "洛图测试商品",
            "型号": "QH-215",
            "网址": "https://item.jd.com/100001.html",
        },
        {
            "年": 2026,
            "月": 5,
            "商场": "JD",
            "标题": "洛图测试商品",
            "型号": "QH-215",
            "网址": "https://item.jd.com/100002.html",
        },
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 2
    assert data["created"] == 2
    assert data["updated"] == 0
    item_ids = {row.item_id for row in db.query(HistoricalMapping).all()}
    assert item_ids == {"100001", "100002"}


def test_import_rejects_non_integral_month(db):
    _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5.9, "商场": "JD", "标题": "洛图测试商品", "型号": "QH-215"
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 0
    assert "月不能为空" in data["errors"][0]["reason"]
    assert db.query(HistoricalMapping).count() == 0


def test_import_same_product_different_months_coexist(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    first = _history_excel([{"年": 2026, "月": 5, "商场": "TMALL", "标题": "同款商品", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=100"}])
    second = _history_excel([{"年": 2026, "月": 6, "商场": "TMALL", "标题": "同款商品", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=100"}])

    client.post("/api/historical/import", files={"file": ("may.xlsx", first, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    resp = client.post("/api/historical/import", files={"file": ("jun.xlsx", second, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert resp.json()["created"] == 1
    assert resp.json()["updated"] == 0
    assert db.query(HistoricalMapping).count() == 2


def test_import_same_product_same_month_updates_existing(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    first = _history_excel([{"年": 2026, "月": 5, "商场": "TMALL", "标题": "旧标题", "型号": "DJI-MINI-4", "销量": 1, "网址": "https://detail.tmall.com/item.htm?id=100"}])
    second = _history_excel([{"年": 2026, "月": 5, "商场": "TMALL", "标题": "新标题", "型号": "DJI-MINI-4", "销量": 9, "网址": "https://detail.tmall.com/item.htm?id=100"}])

    client.post("/api/historical/import", files={"file": ("first.xlsx", first, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    resp = client.post("/api/historical/import", files={"file": ("second.xlsx", second, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert resp.json()["created"] == 0
    assert resp.json()["updated"] == 1
    row = db.query(HistoricalMapping).one()
    assert row.item_name == "新标题"
    assert row.sales_qty == 9
    assert row.import_batch == "second.xlsx"


def test_import_same_product_same_month_different_weeks_coexist(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    w1 = _history_excel([{"年": 2026, "月": 5, "周": "W20", "商场": "TMALL", "标题": "同款商品", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=100"}])
    w2 = _history_excel([{"年": 2026, "月": 5, "周": "W21", "商场": "TMALL", "标题": "同款商品", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=100"}])

    client.post("/api/historical/import", files={"file": ("w20.xlsx", w1, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    client.post("/api/historical/import", files={"file": ("w21.xlsx", w2, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    assert db.query(HistoricalMapping).count() == 2


def test_list_mappings_filters_by_month_model_and_item_keywords(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "DJI Mini 商品", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=100"},
        {"年": 2026, "月": 6, "商场": "JD", "标题": "其他商品", "型号": "DJI-MINI-4", "网址": "https://item.jd.com/200.html"},
    ])
    client.post("/api/historical/import", files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    resp = client.get("/api/historical/mappings", params={"month": "2026-05", "model_keyword": "MINI", "item_keyword": "DJI"})

    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    item = data["items"][0]
    assert set(item.keys()) == {
        "id",
        "platform",
        "item_id",
        "item_url",
        "item_name",
        "brand_raw",
        "brand_code_raw",
        "model_text",
        "model_type",
        "model_id",
        "model_code",
        "standard_model_name",
        "category_code",
        "category_name_raw",
        "year",
        "month_num",
        "month",
        "week",
        "sales_qty",
        "price",
        "sales_amount",
        "import_batch",
        "match_key_type",
        "updated_at",
    }
    assert item["platform"] == "tmall"
    assert item["item_name"] == "DJI Mini 商品"
    assert item["month"] == "2026-05"
    assert item["model_code"] == "DJI-MINI-4"
    assert item["standard_model_name"] == "Mini 4 Pro"


def test_list_mappings_filters_by_platform_import_batch_and_category_code(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI", category_code="drone")
    _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK", category_code="display")
    client = _client(db)
    first = _history_excel([{"年": 2026, "月": 5, "商场": "TMALL", "标题": "无人机商品", "型号": "DJI-MINI-4"}])
    second = _history_excel([{"年": 2026, "月": 5, "商场": "JD", "标题": "显示器商品", "型号": "QH-215"}])

    first_resp = client.post("/api/historical/import", files={"file": ("first.xlsx", first, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    client.post("/api/historical/import", files={"file": ("second.xlsx", second, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    resp = client.get(
        "/api/historical/mappings",
        params={"platform": "TMALL", "import_batch": first_resp.json()["import_batch"], "category_code": "drone"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    item = data["items"][0]
    assert item["platform"] == "tmall"
    assert item["import_batch"] == "first.xlsx"
    assert item["category_code"] == "drone"
    assert item["model_code"] == "DJI-MINI-4"


def test_list_mappings_paginates_with_page_and_page_size(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品1", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=101"},
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品2", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=102"},
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品3", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=103"},
    ])
    client.post("/api/historical/import", files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})

    resp = client.get("/api/historical/mappings", params={"page": 2, "page_size": 2})

    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 3
    assert data["page"] == 2
    assert data["page_size"] == 2
    assert [item["item_id"] for item in data["items"]] == ["101"]


def test_list_batches_returns_count_updated_at_and_orders_newest_first(db):
    _seed_model(db, model_code="DJI-MINI-4", model_name="Mini 4 Pro", brand_code="DJI")
    client = _client(db)
    first = _history_excel([
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品1", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=101"},
        {"年": 2026, "月": 5, "商场": "TMALL", "标题": "商品2", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=102"},
    ])
    second = _history_excel([
        {"年": 2026, "月": 6, "商场": "TMALL", "标题": "商品3", "型号": "DJI-MINI-4", "网址": "https://detail.tmall.com/item.htm?id=103"},
    ])
    client.post("/api/historical/import", files={"file": ("old.xlsx", first, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    client.post("/api/historical/import", files={"file": ("new.xlsx", second, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    db.query(HistoricalMapping).filter(HistoricalMapping.import_batch == "old.xlsx").update(
        {HistoricalMapping.updated_at: datetime(2026, 5, 1, 0, 0, 0)},
        synchronize_session=False,
    )
    db.query(HistoricalMapping).filter(HistoricalMapping.import_batch == "new.xlsx").update(
        {HistoricalMapping.updated_at: datetime(2026, 6, 1, 0, 0, 0)},
        synchronize_session=False,
    )
    db.commit()

    resp = client.get("/api/historical/batches")

    assert resp.status_code == 200
    data = resp.json()
    assert data == [
        {"batch": "new.xlsx", "count": 1, "updated_at": "2026-06-01 08:00:00"},
        {"batch": "old.xlsx", "count": 2, "updated_at": "2026-05-01 08:00:00"},
    ]


def test_list_mappings_and_batch_delete_after_import(db):
    _seed_model(db, model_code="QH-215", model_name="QHTF 21.5", brand_code="ROCK")
    client = _client(db)
    content = _history_excel([{
        "年": 2026, "月": 5, "商场": "JD", "标题": "洛图测试商品", "型号": "QH-215"
    }])

    import_resp = client.post(
        "/api/historical/import",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    import_batch = import_resp.json()["import_batch"]

    list_resp = client.get("/api/historical/mappings")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total"] == 1
    assert len(list_data["items"]) == 1

    delete_resp = client.request(
        "DELETE",
        "/api/historical/mappings/batch",
        json={"import_batch": import_batch},
    )
    assert delete_resp.status_code == 204
    assert db.query(HistoricalMapping).count() == 0


def test_headers_parses_legacy_time_dimension_and_preview_stats(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="laptop", name="笔记本电脑"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "URL": "https://item.jd.com/100188063897.html",
        "品牌+系列": "微软Surface Pro 12（二合一）",
        "年度": "26",
        "时间维度": "26.01",
        "平台": "京东",
        "商品名称": "微软 Surface Pro 12 商品",
        "网址": "https://item.jd.com/100188063897.html",
        "销额": "2107018.08",
        "销量": "305",
        "单价": "6908.256",
        "屏幕尺寸": "12英寸",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("【202601】洛图科技笔记本电脑线上数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["category_code"] == "laptop"
    assert data["mapping"]["item_url"] == "网址"
    assert data["mapping"]["model_text"] == "品牌+系列"
    assert data["preview"][0]["年"] == "2026"
    assert data["preview"][0]["月"] == "1"
    assert data["stats"]["total_rows"] == 1
    assert data["stats"]["importable_rows"] == 1
    assert data["stats"]["missing_required_rows"] == 0
    assert data["stats"]["missing_model_rows"] == 1
    assert data["stats"]["auto_create_model_count"] == 0


def test_import_laptop_splits_series_and_model_type(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="laptop", name="笔记本电脑"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026,
        "月度": 1,
        "平台": "京东",
        "商品名称": "微软 Surface Pro 12 商品",
        "网址": "https://item.jd.com/100188063897.html",
        "品牌": "微软",
        "品牌+系列": "微软Surface Pro 12（二合一）",
        "系列/机型": "Surface Pro 12（二合一）",
        "销量": 305,
        "单价": 6908.256,
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("【202601】洛图科技笔记本电脑线上数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()
    assert preview["mapping"]["model_text"] == "品牌+系列"
    assert preview["mapping"]["model_type"] == "系列/机型"
    assert preview["preview"][0]["型号"] == "微软Surface Pro 12（二合一）"
    assert preview["preview"][0]["机型"] == "Surface Pro 12（二合一）"

    resp = client.post("/api/historical/confirm", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": preview["category_code"],
    })

    assert resp.status_code == 200
    row = db.query(HistoricalMapping).one()
    assert row.model_text == "微软Surface Pro 12（二合一）"
    assert row.model_type == "Surface Pro 12（二合一）"


def test_headers_preview_stats_does_not_use_full_streaming_dataframe(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    if db.query(Category).filter_by(code="router").first() is None:
        db.add(Category(code="router", name="路由器"))
        db.commit()
    client = _client(db)
    content = _history_excel([
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "路由器 商品", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587", "产品系列": "D70"},
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "路由器 商品2", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105588", "产品系列": "D80"},
    ])

    def fail_full_dataframe_read(*args, **kwargs):
        raise AssertionError("headers preview must not build a full streaming DataFrame")

    monkeypatch.setattr("app.api.historical_api._read_sheet_streaming", fail_full_dataframe_read)

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["stats"]["total_rows"] == 2
    assert len(data["preview"]) == 2


def test_headers_counts_rows_missing_required_fields(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "路由器 商品", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587", "产品系列": "D70"},
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105588", "产品系列": "D80"},
    ])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["total_rows"] == 2
    assert stats["importable_rows"] == 1
    assert stats["missing_required_rows"] == 1


def test_headers_unknown_brand_code_not_auto_create_candidate(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "unknown品牌路由器 商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105593",
        "品牌码": "unknown",
        "产品系列": "X1",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 1
    assert stats["auto_create_model_count"] == 0


def test_headers_unknown_brand_name_not_auto_create_candidate(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "unknown brand路由器 商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105594",
        "品牌": "unknown brand",
        "产品系列": "X2",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 1
    assert stats["auto_create_model_count"] == 0


def test_headers_counts_under_branded_missing_model_without_auto_create_candidate(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "无品牌路由器 商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105590",
        "产品系列": "D70",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 1
    assert stats["auto_create_model_count"] == 0


def test_headers_uses_brand_name_as_brand_code_for_ambiguous_model_code(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    _seed_model(db, model_code="SAME-CODE", model_name="Model A", brand_code="BRAND-A", category_code="router")
    _seed_model(db, model_code="SAME-CODE", model_name="Model B", brand_code="BRAND-B", category_code="router")
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "品牌展示名商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105591",
        "品牌": "BRAND-A",
        "型号码": "SAME-CODE",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 0
    assert stats["auto_create_model_count"] == 0


def test_headers_uses_brand_name_as_brand_code_for_ambiguous_model_name(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    _seed_model(db, model_code="MODEL-A", model_name="Shared Name", brand_code="BRAND-A", category_code="router")
    _seed_model(db, model_code="MODEL-B", model_name="Shared Name", brand_code="BRAND-B", category_code="router")
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "品牌展示名商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105592",
        "品牌": "BRAND-A",
        "品牌产品系列": "Shared Name",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 0
    assert stats["auto_create_model_count"] == 0


def test_headers_counts_missing_model_rows_per_row_but_auto_create_candidates_distinct(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "路由器 商品1", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587", "品牌": "追觅", "品牌产品系列": "D70"},
        {"年度": 2025, "月度": "2025.12", "平台": "天猫", "商品名称": "路由器 商品2", "商品网址": "https://detail.tmall.com/item.htm?id=1006960105588", "品牌": "追觅", "品牌产品系列": "D70"},
    ])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 2
    assert stats["auto_create_model_count"] == 1


def test_confirm_auto_creates_missing_model_from_legacy_row(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "渠道类型": "平台电商",
        "商品名称": "追觅生活D70路由器BE3600家用高速WIFI7双频路由器",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587",
        "品牌": "追觅",
        "产品系列": "D70",
        "品牌产品系列": "追觅D70",
        "单价": 399,
        "销量": 4,
        "销额": 1596,
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()

    resp = client.post("/api/historical/confirm", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": preview["category_code"],
    })

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    model = db.query(ModelRecord).one()
    assert model.brand_code == "追觅"
    assert model.model_code == "追觅D70"
    assert model.model_name == "追觅D70"
    assert model.category_code == "router"
    row = db.query(HistoricalMapping).one()
    assert row.model_id == model.id
    assert row.model_text == "追觅D70"
    assert row.model_type == "D70"
    assert row.model_code == "追觅D70"
    assert row.category_code == "router"


def test_import_allows_blank_model_without_auto_create(db):
    db.add(Category(code="door_lock", name="门锁"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026,
        "月度": 4,
        "平台": "京东",
        "宝贝名称": "门锁 商品",
        "宝贝链接": "https://item.jd.com/300001.html",
        "品牌": "品牌A",
        "机型": None,
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("2023-2026.04门锁-传统+新兴.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert db.query(ModelRecord).count() == 0
    row = db.query(HistoricalMapping).one()
    assert row.model_id is None
    assert row.model_code is None


def test_preview_rejects_invalid_temp_file_id(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    client = _client(db)

    resp = client.post("/api/historical/preview", json={
        "temp_file_id": "*",
        "sheet_name": "Sheet1",
        "mapping": {},
        "category_code": "router",
    })

    assert resp.status_code == 400
    assert resp.json()["detail"] == "无效的临时文件 ID"


def test_preview_reports_invalid_mapping_source_column(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "路由器 商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587",
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()
    mapping = dict(preview["mapping"])
    mapping["item_name"] = "不存在列"

    resp = client.post("/api/historical/preview", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": mapping,
        "category_code": preview["category_code"],
    })

    assert resp.status_code == 200
    assert "字段映射不存在：标题 -> 不存在列" in resp.json()["issues"]
    assert resp.json()["mapping"]["item_name"] == "商品名称"


def test_confirm_rejects_invalid_mapping_source_column(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "路由器 商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105587",
    }])
    headers_resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert headers_resp.status_code == 200
    preview = headers_resp.json()
    mapping = dict(preview["mapping"])
    mapping["item_name"] = "不存在列"

    resp = client.post("/api/historical/confirm", json={
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": mapping,
        "category_code": preview["category_code"],
    })

    assert resp.status_code == 422
    assert "字段映射不存在：标题 -> 不存在列" in resp.json()["detail"]


def _seed_tablet_series(db):
    from app.models.schemas import CategoryExtraField

    db.add(Category(code="tablet", name="智能平板"))
    db.add(CategoryExtraField(
        category_code="tablet", field_key="series", field_label="产品系列",
        field_type="text", required=1, sort_order=1,
    ))
    db.commit()


def test_import_tablet_matches_by_brand_series_storage(db):
    """系列品类：按「品牌 + 产品系列 + 型号码(存储)」精确匹配已有型号。"""
    _seed_tablet_series(db)
    model = ModelRecord(
        brand_code="红米",
        model_code="6+128G",
        model_name="6+128G",
        series="REDMI Pad 2 SE",
        category_code="tablet",
    )
    db.add(model)
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026, "月度": "202606", "平台": "京东",
        "商品名称": "红米平板", "商品网址": "https://item.jd.com/1001.html",
        "品牌": "红米", "产品系列": "REDMI Pad 2 SE", "机型": "6+128G",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("智能平板数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    assert data["errors"] == []
    assert db.query(HistoricalMapping).one().model_id == model.id


def test_import_tablet_auto_creates_model_with_series(db):
    """系列品类：匹配不到时创建型号，写入 series 与型号码(存储)。"""
    _seed_tablet_series(db)
    client = _client(db)
    content = _history_excel([{
        "年度": 2026, "月度": "202606", "平台": "京东",
        "商品名称": "红米平板", "商品网址": "https://item.jd.com/1001.html",
        "品牌": "红米", "产品系列": "REDMI Pad 2 SE", "机型": "6+128G",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("智能平板数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 1
    assert data["errors"] == []
    model = db.query(ModelRecord).filter(ModelRecord.category_code == "tablet").one()
    assert model.brand_code == "红米"
    assert model.model_code == "6+128G"
    assert model.series == "REDMI Pad 2 SE"


def test_import_tablet_same_storage_different_series_creates_two_models(db):
    """同品牌、同存储、不同产品系列 → 两条独立型号，不串号。"""
    _seed_tablet_series(db)
    client = _client(db)
    content = _history_excel([
        {
            "年度": 2026, "月度": "202606", "平台": "京东",
            "商品名称": "联想平板A", "商品网址": "https://item.jd.com/2001.html",
            "品牌": "联想", "产品系列": "小新Pad Pro 12.7", "机型": "12+256G",
        },
        {
            "年度": 2026, "月度": "202606", "平台": "京东",
            "商品名称": "联想平板B", "商品网址": "https://item.jd.com/2002.html",
            "品牌": "联想", "产品系列": "拯救者Y700五代", "机型": "12+256G",
        },
    ])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("智能平板数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] == 2
    assert data["errors"] == []
    models = db.query(ModelRecord).filter(ModelRecord.category_code == "tablet").all()
    assert len(models) == 2
    assert {m.series for m in models} == {"小新Pad Pro 12.7", "拯救者Y700五代"}
    assert {m.model_code for m in models} == {"12+256G"}


def test_import_tablet_missing_storage_imports_pending_without_error(db):
    """系列品类：有产品系列但存储为「-」时，按待补导入，不再回退名称匹配报错。"""
    _seed_tablet_series(db)
    client = _client(db)
    content = _history_excel([{
        "年度": 2026, "月度": "202606", "平台": "京东",
        "商品名称": "AOC电纸书小Q", "商品网址": "https://item.jd.com/3001.html",
        "品牌": "AOC", "产品系列": "小Q", "机型": "-",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("智能平板数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["errors"] == []
    assert data["success"] == 1
    assert db.query(HistoricalMapping).one().model_id is None
    assert db.query(ModelRecord).count() == 0


def test_import_tablet_same_storage_different_series_matches_correct_model(db):
    """同品牌同存储不同系列，各自命中对应型号，不误配。"""
    _seed_tablet_series(db)
    m1 = ModelRecord(brand_code="联想", model_code="12+256G", model_name="12+256G", series="小新Pad Pro 12.7", category_code="tablet")
    m2 = ModelRecord(brand_code="联想", model_code="12+256G", model_name="12+256G", series="拯救者Y700五代", category_code="tablet")
    db.add_all([m1, m2])
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2026, "月度": "202606", "平台": "京东",
        "商品名称": "联想平板B", "商品网址": "https://item.jd.com/2002.html",
        "品牌": "联想", "产品系列": "拯救者Y700五代", "机型": "12+256G",
    }])

    resp = client.post(
        "/api/historical/import",
        files={"file": ("智能平板数据库.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    assert resp.json()["success"] == 1
    assert db.query(HistoricalMapping).one().model_id == m2.id


def test_headers_large_file_preview_uses_sampling(db, tmp_path, monkeypatch):
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr("app.api.historical_api.PREVIEW_SAMPLE_ROWS", 2)
    client = _client(db)
    content = _history_excel([
        {"年": 2026, "月": 5, "商场": "JD", "标题": f"商品{i}", "网址": f"https://item.jd.com/{i}.html"}
        for i in range(5)
    ])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("history.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["total_rows"] == 5
    assert data["stats"]["total_rows"] == 5
    assert data["stats"]["sample_rows"] == 2
    assert data["stats"]["sampled"] is True
    assert len(data["preview"]) == 2


def test_create_historical_import_job_merges_multiple_files_into_one_batch(db, tmp_path, monkeypatch):
    from app.models.schemas import HistoricalImportJob

    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    files = []
    for index in (1, 2):
        content = _history_excel([{
            "年度": 2025,
            "月度": 1,
            "平台": "京东",
            "商品名称": f"路由器 {index}",
            "商品网址": f"https://item.jd.com/9000{index}.html",
            "产品系列": f"D{index}",
        }])
        preview = client.post(
            "/api/historical/headers",
            files={"file": (f"路由器-{index}.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        ).json()
        files.append({
            "temp_file_id": preview["temp_file_id"],
            "sheet_name": preview["sheet_name"],
            "mapping": preview["mapping"],
            "category_code": preview["category_code"],
        })

    class FakeThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr("app.api.historical_api.threading.Thread", FakeThread)

    resp = client.post("/api/historical/jobs", json={"files": files})

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "pending"
    assert payload["total_files"] == 2
    assert payload["import_batch"] == "路由器（合并2个文件）"
    job = db.query(HistoricalImportJob).one()
    assert len(job.files_data) == 2


def test_merge_historical_batches_relabels_rows(db):
    for index, batch in enumerate(("批次A", "批次B"), start=1):
        db.add(HistoricalMapping(
            import_batch=batch,
            platform="jd",
            item_id=str(index),
            item_name=f"商品{index}",
            item_name_norm=f"商品{index}",
            year=2026,
            month_num=1,
            month="2026-01",
            match_key_type="item_id",
            raw_payload={"标题": f"商品{index}"},
        ))
    db.commit()
    client = _client(db)

    resp = client.post(
        "/api/historical/mappings/batch/merge",
        json={"batches": ["批次A", "批次B"], "target_batch": "合并批次"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"import_batch": "合并批次", "updated": 2}
    assert {row.import_batch for row in db.query(HistoricalMapping).all()} == {"合并批次"}


def test_historical_import_thread_writes_rows_and_finishes_job(db, tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.api import historical_api
    from app.models.schemas import HistoricalImportJob

    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": 1,
        "平台": "京东",
        "商品名称": "后台导入路由器",
        "商品网址": "https://item.jd.com/91001.html",
        "产品系列": "D90",
        "销量": 3,
    }])
    preview = client.post(
        "/api/historical/headers",
        files={"file": ("路由器-后台.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()

    class FakeThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr("app.api.historical_api.threading.Thread", FakeThread)
    job_resp = client.post("/api/historical/jobs", json={"files": [{
        "temp_file_id": preview["temp_file_id"],
        "sheet_name": preview["sheet_name"],
        "mapping": preview["mapping"],
        "category_code": preview["category_code"],
    }]})
    job_id = job_resp.json()["job_id"]

    TestSession = sessionmaker(bind=db.bind)
    monkeypatch.setattr("app.api.historical_api.SessionLocal", TestSession)
    historical_api._run_historical_import_thread(job_id)

    db.expire_all()
    job = db.query(HistoricalImportJob).filter_by(id=job_id).one()
    assert job.status == "done"
    assert job.progress == 100
    assert job.success_rows == 1
    row = db.query(HistoricalMapping).one()
    assert row.item_name == "后台导入路由器"
    assert row.import_batch == job.import_batch


def test_historical_export_thread_writes_large_batch_to_file(db, tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from openpyxl import load_workbook
    from app.api import historical_api
    from app.models.schemas import HistoricalExportJob

    monkeypatch.setattr("app.api.historical_api.settings.EXPORT_DIR", str(tmp_path))
    model = _seed_model(db)
    for index in range(1, 4):
        db.add(HistoricalMapping(
            import_batch="批次A",
            platform="jd",
            item_id=f"item-{index}",
            item_name=f"商品{index}",
            item_name_norm=f"商品{index}",
            year=2026,
            month_num=1,
            month="2026-01",
            model_id=model.id,
            model_code=model.model_code,
            match_key_type="item_id",
            raw_payload={"标题": f"商品{index}"},
        ))
    db.commit()
    job = HistoricalExportJob(status="pending", import_batch="批次A")
    db.add(job)
    db.commit()
    db.refresh(job)

    TestSession = sessionmaker(bind=db.bind)
    monkeypatch.setattr("app.api.historical_api.SessionLocal", TestSession)
    historical_api._run_historical_export_thread(job.id)

    db.expire_all()
    job = db.query(HistoricalExportJob).filter_by(id=job.id).one()
    assert job.status == "done"
    assert job.progress == 100
    assert job.total_rows == 3
    assert job.processed_rows == 3
    assert job.file_token
    file_path = tmp_path / f"historical_{job.file_token}.xlsx"
    assert file_path.exists()

    workbook = load_workbook(file_path)
    rows = list(workbook["历史库"].iter_rows(values_only=True))
    assert list(rows[0]) == historical_api.HISTORICAL_EXPORT_HEADERS
    assert [row[1] for row in rows[1:]] == ["item-1", "item-2", "item-3"]

    download = _client(db).get(f"/api/historical/export/download/{job.file_token}")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def test_create_historical_export_job_enqueues_background_thread(db, monkeypatch):
    from app.models.schemas import HistoricalExportJob

    class FakeThread:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            pass

    monkeypatch.setattr("app.api.historical_api.threading.Thread", FakeThread)
    client = _client(db)

    resp = client.post("/api/historical/export/jobs", json={"import_batch": "批次A"})

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "pending"
    assert payload["import_batch"] == "批次A"
    job = db.query(HistoricalExportJob).one()
    assert job.status == "pending"
    assert job.category_codes is None


def test_headers_does_not_reuse_model_from_other_category(db, tmp_path, monkeypatch):
    """同品牌同型号若只存在于其它品类，本品类不直接复用，应按新品类型号自动创建。"""
    monkeypatch.setattr("app.api.historical_api.settings.UPLOAD_DIR", str(tmp_path))
    _seed_model(db, model_code="CROSS-1", model_name="Cross", brand_code="BRAND-A", category_code="headphone")
    db.add(Category(code="router", name="路由器"))
    db.commit()
    client = _client(db)
    content = _history_excel([{
        "年度": 2025,
        "月度": "2025.12",
        "平台": "天猫",
        "商品名称": "跨品类型号商品",
        "商品网址": "https://detail.tmall.com/item.htm?id=1006960105599",
        "品牌": "BRAND-A",
        "型号码": "CROSS-1",
    }])

    resp = client.post(
        "/api/historical/headers",
        files={"file": ("路由器数据库202501-202604.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )

    assert resp.status_code == 200
    stats = resp.json()["stats"]
    assert stats["missing_model_rows"] == 1
    assert stats["auto_create_model_count"] == 1
    assert db.query(ModelRecord).filter(ModelRecord.category_code == "headphone").count() == 1
    assert db.query(ModelRecord).filter(ModelRecord.category_code == "router").count() == 0


def test_overseas_history_placeholder_codes_are_not_model_identities(db, tmp_path, monkeypatch):
    from app.api.historical_api import settings

    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    db.add(Category(code="air", name="空净"))
    for code in ("无", "待补"):
        for series in ("S1", "S2"):
            db.add(ModelRecord(category_code="air", brand_code="AIR", series=series,
                               model_code=code, model_name=code))
    db.commit()
    client = _client(db)
    base = {"商场": "虾皮", "年": 2026, "月": 3, "品牌码": "AIR", "品类码": "air"}
    rows = [dict(base, 标题=f"商品{i}", 型号码=code, 型号=name,
                 网址=f"https://shopee.com.my/product/20001/{123450+i}")
            for i, (code, name) in enumerate([
                (" 无 ", "无"), ("待补", "待补"), ("待补型号", "待补型号-air"),
                ("无", None), (None, "待补"), ("无", "待补"),
            ])]
    rows[-1]["品牌码"] = None
    rows[-2]["品牌码"] = "OTHER"
    body = client.post("/api/historical/headers", files={"file": ("空净.xlsx", _history_excel(rows))}).json()
    assert body["stats"]["auto_create_model_count"] == 0
    payload = {key: body[key] for key in ("sheet_name", "mapping", "temp_file_id", "category_code")}
    result = client.post("/api/historical/confirm", json=payload).json()
    assert result["errors"] == []
    assert result["created"] == len(rows)
    assert db.query(ModelRecord).count() == 4
    history = db.query(HistoricalMapping).order_by(HistoricalMapping.item_id).all()
    assert all(h.model_id is None and h.model_code is None for h in history)
    assert history[0].brand_code_raw == "AIR" and history[0].model_code_raw == "无"
    assert history[0].raw_payload["型号"] == "无" and history[0].item_url == rows[0]["网址"]


def test_placeholder_in_one_field_preserves_real_identity_and_ambiguity(db):
    from app.api.historical_api import _import_historical_dataframe, _preview_stats

    model = _seed_model(db, model_name="无绳 Mini")
    for series in ("A", "B"):
        db.add(ModelRecord(brand_code="DJI", category_code="sports_camera", series=series,
                           model_code="REAL", model_name=series))
    db.commit()
    df = pd.DataFrame([{"商场": "amazon", "年": 2026, "月": 3, "标题": str(i),
                        "品牌码": "DJI", "品类码": "sports_camera", "型号码": code, "型号": name}
                       for i, (code, name) in enumerate([
                           ("无", "无绳 Mini"), ("QH-001", "待补"), ("NEW", "无"),
                           ("待补", "无"), ("REAL", "待补"),
                       ])])
    assert _preview_stats(db, df)["auto_create_model_count"] == 1
    result = _import_historical_dataframe(db, df, "air.xls")
    assert result["errors"] == [{"row": 6, "reason": "型号码「REAL」匹配到多个型号"}]
    history = db.query(HistoricalMapping).order_by(HistoricalMapping.item_name).all()
    assert [h.model_id for h in history[:2]] == [model.id, model.id]
    assert history[2].model.model_name == history[2].model_code == "NEW"
    assert history[3].model_id is None
    df.loc[3, "型号码"] = "QH-001"
    assert _import_historical_dataframe(db, df.iloc[[3]], "补录.xls")["updated"] == 1
    assert db.query(HistoricalMapping).filter_by(item_name="3").one().model_id == model.id
    assert db.query(HistoricalMapping).count() == 4
