"""Inline model brand selection. Reuse the brand permission fixture."""
import pytest

from app.models.schemas import BrandRecord, BrandCategory, BrandAlias, ModelRecord
from tests.test_brands_api_permissions import client, seed_data

URL = "/api/brands/for-model"


@pytest.fixture
def existing(client):
    with client.Session() as db:
        seed_data(db)
        db.add_all([
            BrandRecord(brand_code="TLXT", brand_name="原名", brand_alias_name="原写法"),
            BrandRecord(brand_code="FREE"),
            BrandCategory(brand_code="TLXT", category_code="AC"),
            BrandAlias(brand_code="TLXT", alias_name="原写法"),
        ])
        db.commit()
    return client


def choose(client, **changes):
    payload = dict(brand_code=" TLXT ", brand_name="原名", category_code="TV")
    return client.post(URL, json={**payload, **changes})


def categories(client):
    with client.Session() as db:
        return sorted((x.brand_code, x.category_code) for x in db.query(BrandCategory))


def test_preview_add_only_and_repeat(existing):
    preview = choose(existing, brand_name="改名", alias_name="新写法").json()
    assert preview == dict(action="confirm", brand_id=preview["brand_id"], brand_code="TLXT",
                           brand_name="原名", category_name="电视")
    assert categories(existing) == [("TLXT", "AC")]
    assert existing.get("/api/brands?category_code=TV&keyword=TLXT").json()["total"] == 0
    for action in ["linked", "selected"]:
        assert choose(existing, confirm_brand_id=preview["brand_id"], alias_name="新写法").json()["action"] == action
    assert categories(existing) == [("TLXT", "AC"), ("TLXT", "TV")]
    assert existing.get("/api/brands?category_code=TV&keyword=TLXT").json()["total"] == 1
    with existing.Session() as db:
        brand = db.query(BrandRecord).filter_by(brand_code="TLXT").one()
        assert (brand.brand_name, brand.brand_alias_name) == ("原名", "原写法")
        assert db.query(BrandAlias).one().alias_name == "原写法"
        assert not db.query(ModelRecord).filter_by(brand_code="TLXT").first()


@pytest.mark.parametrize("changes,status", [
    ({"brand_code": " -- "}, 400), ({"brand_code": "  "}, 400),
    ({"category_code": ""}, 400), ({"category_code": "invalid"}, 400),
    ({"category_code": "AC"}, 403), ({"confirm_brand_id": 9999}, 409),
    ({"brand_code": "MISSING", "confirm_brand_id": 10}, 409),
    ({"brand_code": "NEW", "alias_name": "原写法"}, 409),
])
def test_invalid_does_not_write(existing, changes, status):
    assert choose(existing, **changes).status_code == status
    assert categories(existing) == [("TLXT", "AC")]
    with existing.Session() as db:
        assert db.query(BrandRecord).count() == 4


def test_revoked_and_stale(existing):
    brand_id = choose(existing).json()["brand_id"]
    existing.current_user.category_permissions = ["removed"]
    assert choose(existing, confirm_brand_id=brand_id).status_code == 403
    existing.current_user.is_admin = 1
    with existing.Session() as db:
        db.query(BrandRecord).filter_by(id=brand_id).update({"brand_name": "变更"})
        db.commit()
    assert choose(existing, confirm_brand_id=brand_id).status_code == 409
    assert categories(existing) == [("TLXT", "AC")]


def test_model_only_association_and_new_code(existing):
    assert choose(existing, brand_code="SONY").json()["action"] == "selected"
    assert choose(existing, brand_code="NEW", alias_name="新写法").json()["action"] == "created"
    assert categories(existing) == [("TLXT", "AC")]
    with existing.Session() as db:
        assert db.query(BrandAlias).filter_by(brand_code="NEW").one().alias_name == "新写法"
    assert existing.post("/api/brands", json={"brand_code":"NEW"}).status_code == 409


def test_unassigned_and_other_writer(existing):
    preview = choose(existing, brand_code="FREE").json()
    assert preview["action"] == "confirm" and preview["brand_name"] is None
    with existing.Session() as db:
        db.add(BrandCategory(brand_code="FREE", category_code="AC"))
        db.commit()
    assert choose(existing, brand_code="FREE", brand_name=None,
                  confirm_brand_id=preview["brand_id"]).json()["action"] == "linked"
    assert categories(existing) == [("FREE", "AC"), ("FREE", "TV"), ("TLXT", "AC")]
