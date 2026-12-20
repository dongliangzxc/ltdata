"""验证 models_api category_code 改造"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.models.database import Base, get_db
from app.models.schemas import BrandRecord, Category
from app.core.auth_deps import get_current_user
from fastapi import FastAPI
from app.api.models_api import router


class DummyUser:
    is_admin = 1
    category_permissions = []


@pytest.fixture
def client():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    app = FastAPI()
    app.include_router(router)

    def override_db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: DummyUser()
    c = TestClient(app)
    # 预置品类和品牌
    s = Session()
    s.add(Category(code="soundbar", name="回音壁"))
    s.add_all([
        BrandRecord(brand_code="SONY", brand_name="索尼"),
        BrandRecord(brand_code="JBL", brand_name="JBL"),
    ])
    s.commit()
    s.close()
    c.session_factory = Session
    return c


@pytest.fixture
def db_session(client):
    s = client.session_factory()
    yield s
    s.close()


def test_create_model_with_category_code(client):
    r = client.post("/api/models", json={
        "brand_code": "SONY", "model_code": "HT-A7000",
        "category_code": "soundbar",
    })
    assert r.status_code == 200
    data = r.json()
    assert data["category_code"] == "soundbar"
    assert data["category_name"] == "回音壁"  # JOIN 填充


def test_list_models_returns_category_name(client):
    client.post("/api/models", json={"brand_code": "JBL", "model_code": "BAR800", "category_code": "soundbar"})
    r = client.get("/api/models")
    assert r.status_code == 200
    items = r.json()["items"]
    assert items[0]["category_name"] == "回音壁"


@pytest.mark.parametrize("size", [1, 120, 501])
def test_list_models_batches_relations_without_loading_unused_specs(client, db_session, size):
    """首次展开不能为每个型号各查一次规格和别名。"""
    from sqlalchemy import event
    from app.models.schemas import ModelRecord, ModelAlias, ModelSpec

    models = [ModelRecord(
        brand_code="永好", brand_name="永好", model_code=f"K{i:04}",
        category_code="soundbar",
    ) for i in range(size)]
    db_session.add_all(models)
    db_session.flush()
    db_session.add_all([
        ModelAlias(model_id=models[0].id, alias_code="中文别名"),
        ModelSpec(model_id=models[0].id, spec_name="尺寸", spec_value="10"),
    ])
    db_session.commit()

    statements = []
    engine = db_session.get_bind()

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", capture)
    try:
        response = client.get("/api/models", params={
            "keyword": "永", "category_code": "soundbar", "page_size": 2000,
        })
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total"] == size
    assert len(result["items"]) == size
    assert result["items"][0]["aliases"][0]["alias_code"] == "中文别名"
    assert all(item["specs"] == [] for item in result["items"])
    assert not any("from model_specs" in sql for sql in statements)
    # 全品类完整性增加一次必填字段批量读取；没有必填项时仍不查询型号规格。
    assert sum('from metadata_specs' in sql for sql in statements) == 1
    assert len(statements) <= 4 + (size + 499) // 500


def test_create_model_without_model_code_stores_null(client):
    r = client.post("/api/models", json={
        "brand_code": "SONY",
        "model_code": "",
        "category_code": "soundbar",
        "model_name": "待补型号",
    })
    assert r.status_code == 200
    assert r.json()["model_code"] is None


def test_create_model_without_model_code_allows_multiple_per_brand(client):
    r1 = client.post("/api/models", json={"brand_code": "SONY", "model_code": None, "category_code": "soundbar"})
    r2 = client.post("/api/models", json={"brand_code": "SONY", "model_code": None, "category_code": "soundbar"})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["model_code"] is None
    assert r2.json()["model_code"] is None


def test_create_model_duplicate_explicit_code_still_rejected(client):
    client.post("/api/models", json={"brand_code": "SONY", "model_code": "XM5"})
    r = client.post("/api/models", json={"brand_code": "SONY", "model_code": "XM5"})
    assert r.status_code == 409


def test_create_model_canonicalizes_category_case(client):
    """大写品类码应规范化为 categories 表的标准小写 code 再入库。"""
    r = client.post("/api/models", json={
        "brand_code": "SONY", "model_code": "HT-A9000",
        "category_code": "SOUNDBAR",
    })
    assert r.status_code == 200
    data = r.json()
    assert data["category_code"] == "soundbar"
    assert data["category_name"] == "回音壁"


def test_list_models_filters_out_empty_shell_models(client, db_session):
    from app.models.schemas import ModelRecord
    db_session.add(ModelRecord(brand_code="JBL", model_code="", model_name=None, category_code="soundbar"))
    db_session.commit()
    client.post("/api/models", json={"brand_code": "JBL", "model_code": "BAR800", "category_code": "soundbar"})
    r = client.get("/api/models")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["model_code"] == "BAR800"


def test_list_models_can_include_placeholder_models(client):
    """产品属性管理传 exclude_placeholder=false 时，'-' 等空壳型号也必须能查到。"""
    r = client.post("/api/models", json={"brand_code": "JBL", "model_code": "-", "category_code": "soundbar"})
    assert r.status_code == 200
    assert r.json()["model_code"] == "-"

    hidden = client.get("/api/models").json()["items"]
    assert all(item["model_code"] != "-" for item in hidden)

    shown = client.get("/api/models", params={"exclude_placeholder": "false"}).json()["items"]
    assert any(item["model_code"] == "-" for item in shown)


def test_list_models_keyword_matches_brand_code(client, db_session):
    """型号搜索 keyword 应能命中品牌码（品牌名不同、型号名/码为空时也搜得到）。"""
    from app.models.schemas import ModelRecord
    db_session.add(ModelRecord(
        brand_code="好记星", brand_name="（Ozing）",
        model_code=None, model_name=None, category_code="soundbar",
    ))
    db_session.commit()

    r = client.get("/api/models", params={"keyword": "好记星", "exclude_placeholder": "false"})
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert r.json()["items"][0]["brand_code"] == "好记星"


def test_list_models_brand_filter_matches_brand_name(client, db_session):
    """列表「搜索品牌」按品牌码或品牌名都能命中（品牌列展示的是品牌名）。"""
    from app.models.schemas import ModelRecord
    db_session.add(ModelRecord(
        brand_code="DJI1", brand_name="大疆1",
        model_code="M1", model_name=None, category_code="soundbar",
    ))
    db_session.commit()

    by_code = client.get("/api/models", params={"brand_code": "DJI1"}).json()
    assert by_code["total"] == 1

    by_name = client.get("/api/models", params={"brand_code": "大疆1"}).json()
    assert by_name["total"] == 1
    assert by_name["items"][0]["brand_code"] == "DJI1"


def test_update_model_can_clear_model_code(client):
    created = client.post("/api/models", json={
        "brand_code": "SONY", "model_code": "XM5", "category_code": "soundbar",
    }).json()

    response = client.put(f"/api/models/{created['id']}", json={
        "brand_code": "SONY",
        "model_code": "",
        "category_code": "soundbar",
        "model_name": "待补型号",
    })
    assert response.status_code == 200, response.text
    assert response.json()["model_code"] is None

    rows = client.get("/api/models", params={
        "category_code": "soundbar", "exclude_placeholder": "false",
    }).json()["items"]
    row = next(item for item in rows if item["id"] == created["id"])
    assert row["model_code"] is None
    assert row["model_name"] == "待补型号"


@pytest.fixture
def clean_model_job(db_session):
    from app.models.schemas import CategoryExtraField, CleanJobRecord, MetadataSpec

    job = CleanJobRecord(category_code="soundbar", dispatch_category_code="other")
    db_session.add_all([
        job, Category(code="other", name="其他品类"),
        CategoryExtraField(category_code="soundbar", field_key="series", field_label="产品系列", required=1),
        MetadataSpec(category_code="soundbar", spec_name="功率", spec_type="文本型", required=1),
    ])
    db_session.commit()
    return job.id


def test_clean_model_brand_only_and_catalog_rules(client, db_session, clean_model_job):
    from app.models.schemas import BrandCategory, ModelRecord, ModelSpec

    url = f"/api/models?clean_job_id={clean_model_job}"
    payload = {"brand_code": "SONY", "category_code": "soundbar"}
    for body in [{"brand_code": "SONY"}, dict(payload, series="  ", model_code=" ")]:
        response = client.post(url, json=body)
        assert response.status_code == 200, response.text
        model = response.json()
        assert model["category_code"] == "soundbar" and model["brand_name"] == "索尼"
        assert model["model_code"] is model["series"] is model["model_name"] is None
        assert not model["attributes_complete"] and model["missing_required_specs"] == ["功率"]
    assert client.post("/api/models", json=payload).status_code == 422
    assert client.put(f"/api/models/{model['id']}?clean_job_id={clean_model_job}", json=payload).status_code == 422
    assert db_session.query(ModelRecord).count() == 2
    assert db_session.query(ModelSpec).count() == 0
    assert db_session.query(BrandCategory).filter_by(category_code="soundbar", brand_code="SONY").count() == 1


def test_clean_model_optional_values_and_duplicate(client, db_session, clean_model_job):
    from app.models.schemas import CleanJobRecord, ModelRecord

    job = db_session.get(CleanJobRecord, clean_model_job)
    job.category_code, job.dispatch_category_code = None, "soundbar"
    db_session.commit()
    url = f"/api/models?clean_job_id={clean_model_job}"
    payload = dict(brand_code="JBL", category_code="soundbar", model_code="X", model_name="X1",
                   specs=[dict(spec_name="功率", spec_value="20W")])
    for series in [None, " A "]:
        body = dict(payload, series=series)
        response = client.post(url, json=body)
        assert response.status_code == 200, response.text
        model = response.json()
        assert model["series"] == ("A" if series else None) and model["attributes_complete"]
        assert model["specs"][0]["spec_value"] == "20W" and model["model_name"] == "X1"
        assert client.post(url, json=body).status_code == 409
    assert db_session.query(ModelRecord).count() == 2


def test_clean_model_invalid_context_and_brand_no_writes(client, db_session, clean_model_job):
    from app.models.schemas import BrandCategory, CleanJobRecord, ModelRecord

    base = "/api/models?clean_job_id="
    url = base + str(clean_model_job)
    for brand, status in [({}, 422), ({"brand_code": "  "}, 400), ({"brand_code": "UNKNOWN"}, 400)]:
        assert client.post(url, json=brand).status_code == status
    payload = {"brand_code": "SONY"}
    assert client.post(base + "99999", json=payload).status_code == 404
    assert client.post(url, json=dict(payload, category_code="other")).status_code == 422
    job = db_session.get(CleanJobRecord, clean_model_job)
    job.category_code = job.dispatch_category_code = None
    db_session.commit()
    assert client.post(url, json=payload).status_code == 422
    assert db_session.query(ModelRecord).count() == db_session.query(BrandCategory).count() == 0
