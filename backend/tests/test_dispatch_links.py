"""Real dispatch router and disposable SQL database."""
import pytest
from tests.test_dispatch_api import client_and_db, _set_dispatch_user
from tests.test_dispatch_coverage_comparison import rules
from app.models.schemas import DispatchBatch, DispatchItem, RawDataRecord, UploadFileRecord

API = "/api/dispatch/link-check"


def add(db, qty, url="a", *, month=202601, platform="JD", country="CN", brand="Alpha",
        raw_brand="备用", week=0, categories=("headphone",), status="done"):
    file = UploadFileRecord(filename="items.xlsx", platform=platform, status="done")
    db.add(file)
    db.flush()
    batch = DispatchBatch(file_id=file.id, status=status)
    row = RawDataRecord(file_id=file.id, month=month, week_of_month=week, platform=platform,
                        item_url=url, country_code=country, sales_qty=qty, brand_std=brand, brand_raw=raw_brand)
    db.add_all([row, batch])
    db.flush()
    for code in categories:
        db.add(DispatchItem(batch_id=batch.id, raw_data_id=row.id, category_code=code))
    db.commit()
    return row


def get(client, **params):
    r = client.get(API, params={"month": 202601, **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_latest_monthly_only_grouping_and_brand(client_and_db):
    c, db = client_and_db
    rules(db)
    add(db, 20, " a ", categories=("headphone", "speaker"))
    add(db, 10, platform="jd", brand=" ", raw_brand="100%_A")
    add(db, 20, month=202512, brand="Older")
    add(db, None, month=202510)
    add(db, 5, month=202509)
    add(db, 555, "prior only", month=202511)
    for link in ("   ", None, ""):
        add(db, 900, link)
    add(db, 900, week=1)
    add(db, 900, status="running")
    add(db, 900, categories=())
    add(db, 2, "A")
    add(db, 3, country="US")
    add(db, 4, platform="tmall")
    add(db, 5, platform="hidden", month=209902)
    add(db, 6, platform="hidden", month=202613)
    assert c.get(API + "/options").json() == dict(months=[202601, 202512, 202511, 202510, 202509],
                                                   platforms=["jd", "tmall"])
    data = get(c)
    assert data["total"] == 4 and data["sales_qty"] == 39
    assert data["months"] == [202601, 202512, 202511, 202510]
    row = data["rows"][0]
    assert row["brand"] == "100%_A" and row["sales"] == [30, 20, None, 0] and row["change_pct"] == 50
    assert get(c, platform=" JD ", brand=" %_a ")["rows"] == [row]
    assert get(c, brand="Older")["total"] == 0
    assert get(c, category_code="speaker")["rows"][0]["sales"] == [20, None, None, None]


def test_latest_done_and_visibility_including_history(client_and_db):
    c, db = client_and_db
    rules(db)
    old = add(db, 999)
    file = db.get(UploadFileRecord, old.file_id)
    file.batch_key = "combined"
    db.query(DispatchBatch).filter_by(file_id=file.id).one().batch_key = "combined"
    db.add(DispatchBatch(file_id=file.id, status="done"))
    db.commit()
    current = add(db, 15)
    db.add_all([DispatchBatch(file_id=current.file_id, status=s) for s in ("error", "running")])
    add(db, 10, month=202512)
    add(db, 300, month=202512, categories=("speaker",))
    add(db, 900, platform="secret", month=202602, categories=("speaker",))
    add(db, 100, categories=("speaker",))
    assert get(c)["rows"][0]["sales"] == [115, 310, None, None]
    _set_dispatch_user(c, category_permissions=["headphone"])
    assert c.get(API + "/options").json() == {"months": [202601, 202512], "platforms": ["jd"]}
    assert get(c)["rows"][0]["sales"] == [15, 10, None, None]
    assert c.get(API, params=dict(month=202601, category_code="speaker")).status_code == 403
    _set_dispatch_user(c, category_permissions=["unknown"])
    assert get(c)["total"] == 0 and not c.get(API + "/options").json()["months"]


def test_change_sort_range_and_pagination(client_and_db):
    c, db = client_and_db
    for url, qty, prev in [("a", 4, 3), ("b", -15, -10), ("c", 0, 0), ("d", 4, None), ("e", 9, 0)]:
        add(db, qty, url, brand=url)
        if prev is not None:
            add(db, prev, url, month=202512)
    def links(**p):
        return "".join(r["item_url"] for r in get(c, **p)["rows"])
    assert links(sort="brand_asc") == "abcde"
    assert links(sort="brand_desc") == "edcba"
    assert links(sort="sales_desc") == "eadcb"
    assert links(sort="sales_asc") == "bcade"
    assert links(sort="change_desc") == "abcde"
    assert links(sort="change_asc") == "bacde"
    assert links(change_min=-50, change_max=33.33) == "ab"
    assert links(sales_min=4, sales_max=4, change_min=33.33, change_max=33.33) == "a"
    assert links(sales_min=0, sales_max=0) == "c"
    assert links(change_max=0) == "b"
    assert links(page=2, page_size=2) == "dc"
    for page in (1, 2, 3, 4):
        data = get(c, page=page, page_size=2)
        assert data["total"] == 5 and data["sales_qty"] == 2
    assert links(page=4, page_size=2) == ""
    assert get(c, sales_min=100)["sales_qty"] == 0


@pytest.mark.parametrize("params", [
    dict(month=202613), dict(month=209902), dict(month=99912), dict(sort="random"),
    dict(sales_min=1, sales_max=0), dict(change_min=0, change_max=-1),
    dict(change_min="NaN"), dict(change_max="inf"), dict(page_size=201),
    dict(page=0), dict(sales_max="1.2"), dict(brand="x"*201),
])
def test_invalid_filters(client_and_db, params):
    c, _ = client_and_db
    assert c.get(API, params={"month": 202601, **params}).status_code in (400, 422)
