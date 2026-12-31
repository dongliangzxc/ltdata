import pytest
from app.models.schemas import MatchResult, ModelRecord, RawDataRecord, CleanJobRecord
from app.services.match_evidence import conflict
from app.services.matcher import run_match, run_match_for_result
from app.services.publisher import run_publish
from tests.test_publisher_batches import analytics_db
from tests.test_historical_matcher import _seed, _add_history
from tests.test_ai_match_confirmation import h


@pytest.mark.parametrize("title,issue", [
    ("星川 M27Q 27英寸 165Hz", False), ("星川 M27Q 27英寸 240Hz", True),
    ("星川 M27Q Pro", True), ("星川 M27Q 32寸", True), ("M27Q 4K", True),
    ("M27Q 2K",False), ("M27Q 165Hz / 240Hz",True), ("星川 M32Q",True)])
def test_explicit_conflict(title,issue):
    model = dict(model_code="M27Q",specifications={"尺寸":"27","刷新率":"165Hz","分辨率":"2K"})
    assert bool(conflict(title,model)) == issue


def test_changed_model_same_id_disputed_on_both_paths(db, analytics_db):
    job, mid = _seed(db,item_name="Sony HT-A9000 soundbar")
    db.get(CleanJobRecord,job).category_code="soundbar"
    model=db.get(ModelRecord,mid)
    model.model_name=model.model_code="HT-A7000"
    _add_history(db,model_id=mid,model_code="HT-A7000")
    db.commit()
    assert run_match(db,job)["matched"]==0
    mr = db.query(MatchResult).one()
    assert mr.match_status=="disputed" and "HTA9000" in mr.dispute_reason
    assert run_publish(db,analytics_db,job)["published_count"]==0
    mr.match_status="pending"
    mr.dispute_reason=None
    run_match_for_result(db,mr.id)
    assert mr.match_status=="disputed" and mr.model_id==mid


@pytest.mark.parametrize("which,evidence", [(2,"验收品牌"),(1,"验收品牌"),(2,"K20"),(2,"K20 Pro 8+256")])
def test_brand_or_wrong_variant_never_confirms(h,which,evidence):
    h.decision.update(model_id=h.m2 if which==2 else h.m1,evidence=evidence,confidence=0.99)
    assert h.client.post(h.url).json()["outcome"]=="uncertain"
    assert h.db.get(MatchResult,h.mr).match_status=="pending"


def test_monitor_accessory_prevents_reuse(db):
    job, mid = _seed(db, item_name="星川 M27Q 显示器支架")
    db.get(CleanJobRecord, job).category_code = "monitor"
    m = db.get(ModelRecord, mid)
    m.category_code, m.model_code, m.model_name = "monitor", "M27Q", "M27Q"
    _add_history(db, model_id=mid, model_code="M27Q").category_code = "monitor"
    db.commit()
    assert run_match(db, job)["matched"] == 0
    row = db.query(MatchResult).one()
    assert row.match_status == "disputed" and "配件" in row.dispute_reason
