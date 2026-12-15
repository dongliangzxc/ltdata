"""January-1 week rule, real file import and downstream period isolation."""
from datetime import date, datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook
from app.models.schemas import RawDataRecord, UploadFileRecord, UploadConfirmJob, CleanedDataRecord
from app.services.data_period import normalize_week, apply_record_period
from app.services import data_period as periods
from app.services.clean_task_snapshot import upsert_monthly_task_snapshot
from app.services.data_cleaner import run_clean
from app.api import dispatch_api, rawdata
from tests.test_upload_cases import harness, finish_upload
from tests.test_weekly_upload_selection import prepare
from tests.test_weekly_periods import _seed, _client


@pytest.mark.parametrize(('value', 'expected'), [
    ('2025/12/29', 202601), ('2026/1/5', 202602), ('2026/12/21', 202652),
    ('2026/12/28', 202701), ('2027/1/4', 202702), ('2027/12/27', 202801),
    ('2022/12/26', 202301), ('2023/12/25', 202353), ('2024/1/1', 202401),
    (date(2026, 12, 28), 202701), (datetime(2026, 12, 28), 202701),
    ('2027W01', 202701), ('202701', 202701), (202701, 202701), ('2023W53', 202353),
])
def test_confirmed_examples_and_input_forms(value, expected):
    assert normalize_week(value, required=True) == expected


def test_four_hundred_year_calendar_covers_all_january_weekdays_and_leap_years():
    # Independent oracle: enumerate Mondays between the two January-1 weeks.
    for year in range(2000, 2400):
        jan1, next_jan1 = date(year, 1, 1), date(year + 1, 1, 1)
        start = jan1 - timedelta(days=jan1.weekday())
        end = next_jan1 - timedelta(days=next_jan1.weekday())
        count = 0
        while start < end:
            count += 1
            assert normalize_week(start) == year * 100 + count
            assert normalize_week(f'{year}W{count:02d}') == year * 100 + count
            start += timedelta(days=7)
        assert periods.year_week_count(year) == count
        with pytest.raises(ValueError):
            normalize_week(f'{year}W{count+1:02d}')


@pytest.mark.parametrize('value', ['2026W53', 202653, '2027W53', '2026W00', '2026W54',
    '2026/12/29', '2026/2/30', '2026-12-28T01:00:00', datetime(2026,12,28,1), True])
def test_invalid_dates_and_nonexistent_weeks_are_rejected(value):
    with pytest.raises(ValueError):
        normalize_week(value, required=True)


def test_month_priority_and_manual_week_conflicts():
    r = apply_record_period({'week':'2026/12/28'}, period_type='week', default_week='2027W01')
    assert (r['month'], r['week_of_month'], r['week']) == (202612, 202701, '2027W01')
    assert apply_record_period({'month':202701,'week':'2026/12/28'},period_type='week')['month'] == 202701
    for options in [dict(period_type='month'), dict(period_type='week', default_week='2027W02')]:
        with pytest.raises(ValueError):
            apply_record_period({'week':'2026/12/28'}, **options)


def source_rows():
    return [[None,w,'jd','same','周度验收耳机',q,q*10,10] for w,q in
            [(date(2026,12,21),1),(date(2026,12,28),2),(date(2027,1,4),3)]]


def test_real_excel_dates_selection_metadata_quantities_and_repeat(harness):
    payload = prepare(harness, source_rows(), ['2027W01'])
    report = harness.client.post('/api/upload/validate', json=payload)
    assert report.status_code == 200, report.text
    assert report.json()['weeks'] == [202701]
    assert (report.json()['selected_rows'], report.json()['excluded_rows']) == (1,2)
    for expected_inserted in [1,0]:
        payload = prepare(harness, source_rows(), ['2027W01'])
        result = finish_upload(harness,harness.client.post('/api/upload/confirm',json=payload))
        assert (result['inserted'],result['skipped']) == (expected_inserted,1-expected_inserted)
    with harness.sessions() as db:
        r=db.query(RawDataRecord).one()
        assert (r.month,r.week_of_month,r.week,r.sales_qty,int(r.sales_amount)) == (202612,202701,'2027W01',2,20)
        assert all(f.weeks == [202701] for f in db.query(UploadFileRecord))
    # Import the rest independently; no cross-week dedup or quantity multiplication.
    result=finish_upload(harness,harness.client.post('/api/upload/confirm',json=prepare(harness,source_rows(),[])))
    assert (result['inserted'],result['skipped']) == (2,1)
    with harness.sessions() as db:
        assert sorted((r.month,r.week_of_month) for r in db.query(RawDataRecord)) == [(202612,202652),(202612,202701),(202701,202702)]
        assert sum(r.sales_qty for r in db.query(RawDataRecord)) == 6


@pytest.mark.parametrize('bad', ['2026W53','2026/12/29','2026/2/30'])
def test_invalid_file_fails_before_job_or_data_write(harness,bad):
    rows=source_rows();rows[1][1]=bad
    payload=prepare(harness,rows,[])
    for endpoint in ['validate','confirm']:
        r=harness.client.post('/api/upload/'+endpoint,json=payload)
        assert r.status_code == 422,r.text
        assert '第3行' in r.json()['detail']
    with harness.sessions() as db:
        assert db.query(RawDataRecord).count() == db.query(UploadConfirmJob).count() == 0


def test_annual_keys_flow_through_dispatch_tasks_cleaning_filters_and_export(db):
    rows,_=_seed(db)
    for row,w in zip(rows,[0,202652,202701]):
        row.week_of_month=w;row.week=None if not w else f'{w//100}W{w%100:02d}'
    db.commit()
    for w in [0,202652,202701]:
        job,count,_,_=upsert_monthly_task_snapshot(db,category_code='weekly_test',platform='jd',month=202611,week=w,rules=None)
        assert count == 1
        assert run_clean(db,job.id,[rows[0].file_id],{'dedup':True}) == 1
        assert db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).one().week_of_month == w
    c=_client(db,rawdata.router)
    r=c.get('/api/rawdata',params={'period_type':'week','week':'2027W01'})
    assert r.status_code==200 and r.json()['total']==1
    assert r.json()['items'][0]['week_of_month']==202701
    assert c.get('/api/rawdata',params={'period_type':'month'}).json()['total']==1
    query=dispatch_api._latest_dispatch_export_query(db,'weekly_test','jd',[202611],period_type='week',weeks=[202701])
    buf=BytesIO();dispatch_api._write_dispatch_export_query(query,1,buf)
    values=list(load_workbook(BytesIO(buf.getvalue())).active.values)
    assert len(values)==2 and values[1][values[0].index('周次')]=='2027W01'
