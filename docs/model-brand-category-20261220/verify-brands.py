"""Read-only comparison of deployed category filtering with independent membership SQL."""
from sqlalchemy import text
from app.api.brands_api import list_brands
from app.models.database import SessionLocal
from app.models.schemas import User

with SessionLocal() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    db.execute(text('SET SESSION MAX_EXECUTION_TIME=10000'))
    category = db.execute(text("SELECT code FROM categories WHERE name=:name"),
                          {"name": "XR和智能眼镜"}).scalar_one()
    expected = set(db.execute(text("""
        SELECT DISTINCT b.brand_code FROM brands b
        JOIN (
            SELECT brand_code FROM brand_categories WHERE category_code=:code
            UNION ALL
            SELECT TRIM(brand_code) FROM models WHERE category_code=:code
        ) AS scoped ON b.brand_code=scoped.brand_code
    """), {'code': category}).scalars())
    assert expected
    viewer = User(is_admin=0, category_permissions=[category], permissions=['processing_workbench'])
    def codes(keyword):
        found = set()
        for page in range(1, 101):
            result = list_brands(keyword=keyword, category_code=category, page=page,
                                 page_size=2000, db=db, current_user=viewer)
            for item in result.items:
                found.add(item.brand_code)
            if len(found) == result.total:
                return found
            assert result.items
        raise AssertionError("Unfinished pagination")

    actual = codes(None)
    assert actual == expected
    hits = codes("飞利浦")
    assert hits <= expected
    print("XR category", category, "brand count", len(actual), "keyword hits", len(hits),
          "out of scope", len(hits-expected), "SQL membership verified")
    db.rollback()
