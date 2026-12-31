import pytest
from app.models.schemas import (Category, MatchResult, ModelRecord, ModelSpec, User,
    ItemUrlMapping, CleanJobRecord, RawDataRecord, MetadataSpec, CleanTaskRun)
from app.services import monitor_assist
from tests.test_ai_match_confirmation import h


@pytest.fixture
def monitor(h):
    h.db.add(Category(code="monitor",name="显示器"))
    h.db.get(CleanJobRecord,h.job).category_code="monitor"
    for mid,code,hz in [(h.m1,"M27Q","165Hz"),(h.m2,"M27Q Pro","180Hz")]:
        m=h.db.get(ModelRecord,mid)
        m.model_code=m.model_name=code
        m.category_code="monitor"
        m.brand_name="星川"
        h.db.add(ModelSpec(model_id=mid,spec_name="刷新率",spec_value=hz))
    rd=h.db.get(RawDataRecord,h.raw)
    rd.item_name="星川 M27Q Pro 180Hz"
    rd.brand_raw="星川"
    h.db.commit()
    h.link=f"/api/match/ai/monitor/{h.job}"
    return h


def payload(h):
    r=h.client.get(h.link)
    assert r.status_code==200,r.text
    row=r.json()["items"][0]
    return dict(match_id=h.mr, version=row["version"], action="accept",model_id=h.m2)


def test_review_confirm_and_undo(monitor):
    h=monitor
    p=payload(h)
    assert h.client.post(h.link+"/review",json=dict(p,model_id=h.m1)).status_code==422
    r=h.client.post(h.link+"/review",json=p)
    assert r.status_code==200,r.text
    assert r.json()["status"]=="confirmed" and not h.calls
    assert not h.db.query(ItemUrlMapping).count()
    assert h.client.post(h.link+"/review",json=p).status_code==409
    undo=dict(p,version=r.json()["version"],action="undo")
    assert h.client.post(h.link+"/review",json=undo).json()["status"]=="pending"
    assert h.client.post(h.link+"/review",json=undo).status_code==409


@pytest.mark.parametrize("field",["title","spec","disabled","status","country","queued","other_job"])
def test_stale_rejected(monitor,field):
    h=monitor
    p=payload(h)
    row=h.db.get(MatchResult,h.mr)
    if field=="title":h.db.get(RawDataRecord,h.raw).item_name="change"
    if field=="spec":h.db.query(ModelSpec).filter_by(model_id=h.m2).one().spec_value="200Hz"
    if field=="disabled":row.is_disabled=1
    if field=="status":h.db.get(ModelRecord,h.m2).status="inactive"
    if field=="country":h.db.get(RawDataRecord,h.raw).country_code="DE"
    if field=="queued":h.db.add(CleanTaskRun(clean_job_id=h.job,state="queued"))
    if field=="other_job":row.clean_job_id=h.other
    h.db.commit()
    assert h.client.post(h.link+"/review",json=p).status_code==409
    assert row.match_status=="pending"


@pytest.mark.parametrize("denial,code",[("category",404),("permission",403),("inactive",403)])
def test_permission_checks(monitor,denial,code):
    h=monitor
    p=payload(h)
    h.user.is_admin=0
    h.user.category_permissions=["tablet"] if denial=="category" else ["monitor"]
    h.user.permissions=[] if denial=="permission" else ["processing_workbench"]
    if denial=="inactive":h.user.is_active=0
    h.db.commit()
    assert h.client.get(h.link).status_code==code
    assert h.client.post(h.link+"/review",json=p).status_code==code


def test_history_conflict_must_dispute(monitor):
    h=monitor
    r=h.db.get(MatchResult,h.mr)
    r.match_status,r.match_source,r.model_id="matched","historical",h.m1
    h.db.commit()
    def fetch():
        return h.client.get(h.link+"?scope=history").json()["items"][0]
    row=fetch()
    assert row["previous"]=="M27Q" and row["conflict"]
    p=dict(match_id=r.id,version=row["version"],action="accept",model_id=h.m2)
    assert h.client.post(h.link+"/review",json=p).status_code==409
    assert h.client.post(h.link+"/review",json=dict(p,action="dispute")).json()["status"]=="disputed"
    assert h.client.post(h.link+"/review",json=dict(p,version=fetch()["version"])).json()["status"]=="confirmed"
    assert h.client.get(h.link+"?scope=history").json()["total"]==0


def test_missing_required_spec_requires_review(monitor):
    h=monitor
    h.db.add(MetadataSpec(category_code="monitor",spec_name="尺寸",spec_type="text",required=True))
    h.db.commit()
    assert h.client.get(h.link).json()["items"][0]["choices"][0]["id"] == h.m2
    assert h.client.post(h.link+"/review",json=payload(h)).json()["status"]=="model_pending"


def test_no_auto_selection_for_accessories(monitor):
    h=monitor
    h.db.get(RawDataRecord,h.raw).item_name="星川 M27Q Pro 显示器支架"
    h.db.commit()
    row=h.client.get(h.link).json()["items"][0]
    assert row["choices"]==[] and "配件" in row["conflict"]
    assert h.client.get(h.link+"?page=0").status_code==422
    assert h.client.get(h.link+"?page=2").json()["items"]==[]


@pytest.mark.parametrize("title,brand", [
    ("星川 XM27Q Pro 27英寸", "星川"),
    ("星川 M27Q Pro 180Hz", "不同品牌"),
    ("星川 M27Q Pro 165Hz", "星川"),
    ("星川 M27Q Pro 180Hz 240Hz", "星川"),
])
def test_disagreement_blocks_action(monitor, title, brand):
    h = monitor
    raw = h.db.get(RawDataRecord, h.raw)
    raw.item_name, raw.brand_raw = title, brand
    h.db.commit()
    assert not h.client.get(h.link).json()["items"][0]["choices"]
    assert h.client.post(h.link+"/review", json=payload(h)).status_code == 422
    assert h.db.get(MatchResult, h.mr).match_status == "pending"


def test_model_pending_undo(monitor):
    h = monitor
    h.db.add(MetadataSpec(category_code="monitor", spec_name="尺寸", spec_type="text", required=True))
    h.db.commit()
    p = payload(h)
    r = h.client.post(h.link+"/review", json=p).json()
    assert r["status"] == "model_pending"
    undo = dict(p, version=r["version"], action="undo")
    assert h.client.post(h.link+"/review", json=undo).json()["status"] == "pending"


def test_rerun_preserves_explicit_analyst_choice(monitor):
    from app.services.matcher import run_match
    h = monitor
    assert h.client.post(h.link+"/review", json=payload(h)).json()["status"] == "confirmed"
    run_match(h.db, h.job)
    h.db.expire_all()
    row = h.db.get(MatchResult, h.mr)
    assert (row.match_status, row.model_id, row.match_source) == ("confirmed", h.m2, "monitor_assist")


def test_old_history_brand_changed(monitor):
    h = monitor
    row = h.db.get(MatchResult, h.mr)
    row.match_status, row.match_source, row.model_id = "matched", "historical", h.m2
    h.db.get(RawDataRecord, h.raw).brand_raw = "另一品牌"
    h.db.commit()
    item = h.client.get(h.link+"?scope=history").json()["items"][0]
    assert "品牌" in item["conflict"] and not item["choices"]
    assert row.match_status == "matched"


def test_mixed_rate_not_confirmable_even_when_named_or_high_confidence(monitor):
    h = monitor
    h.db.get(RawDataRecord,h.raw).item_name = "星川 M27Q Pro 原生180Hz 超频200Hz"
    h.db.commit()
    row = h.client.get(h.link).json()["items"][0]
    assert "多种刷新率" in row["choices"][0]["issue"]
    assert h.client.post(h.link+"/review", json=payload(h)).status_code == 422
    h.decision.update(model_id=h.m2, evidence="M27Q Pro", confidence=0.999)
    assert h.client.post(h.url).json()["outcome"] == "uncertain"
    assert h.db.get(MatchResult, h.mr).match_status == "pending"


@pytest.mark.parametrize("source", ["historical", "s0", "previous_edit"])
def test_overlapping_rate_hint_can_be_disputed_and_undone(monitor, source):
    h = monitor
    h.db.get(RawDataRecord,h.raw).item_name = "星川 M27Q 144/165Hz"
    row = h.db.get(MatchResult,h.mr)
    row.match_status, row.match_source, row.model_id = "matched", source, h.m1
    h.db.commit()
    before = h.client.get(h.link+"?scope=history").json()["items"][0]
    assert not before["conflict"] and "多种刷新率" in before["hint"]
    action = dict(match_id=row.id, version=before["version"], action="dispute")
    updated = h.client.post(h.link+"/review", json=action).json()
    assert updated["status"] == "disputed"
    review = h.client.get(h.link+"?scope=history").json()["items"][0]
    assert review["conflict"] and review["status"] == "disputed"
    undo = dict(action, action="undo", version=updated["version"])
    assert h.client.post(h.link+"/review", json=undo).json()["status"] == "matched"


def test_same_code_different_suffix_cannot_reuse_base(monitor):
    h = monitor
    h.db.get(RawDataRecord,h.raw).item_name = "星川 XQ246-W 180Hz"
    for mid,code in [(h.m1,"XQ246-R"),(h.m2,"XQ246-W")]:
        m = h.db.get(ModelRecord,mid)
        m.model_name = m.model_code = code
    row = h.db.get(MatchResult,h.mr)
    row.match_status, row.match_source, row.model_id = "matched","historical",h.m1
    h.db.commit()
    before = h.client.get(h.link+"?scope=history").json()["items"][0]
    assert "XQ246W" in before["conflict"] and before["choices"][0]["id"] == h.m2
    assert row.match_status == "matched"


def test_only_visible_suggestions_can_be_accepted(monitor, monkeypatch):
    h = monitor

    def shortlist(raw, catalog, index):
        model = catalog[h.m2]
        # Keep a valid explicit match outside the visible three, to isolate the server-side limit.
        other = [dict(model, id=100 + n, model_code=f"T{n}X", model_name=f"T{n}X") for n in range(3)]
        return [(0, 2, m) for m in other + [model]]

    monkeypatch.setattr(monitor_assist, "_shortlist", shortlist)
    data = payload(h)
    shown = h.client.get(h.link).json()["items"][0]["choices"]
    assert [m["id"] for m in shown] == [100, 101, 102]
    response = h.client.post(h.link + "/review", json=data)
    assert response.status_code == 422 and "不可选用此型号" in response.text
    assert h.db.get(MatchResult, h.mr).match_status == "pending"
