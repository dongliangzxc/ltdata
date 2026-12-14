"""Independent SQL and real-workbook checks after filtered recovery acceptance."""
from pathlib import Path
import os,json,sqlite3
from openpyxl import load_workbook
OUT=Path(os.environ['QA_OUTPUT_DIR']);env=json.loads((OUT/'environment.json').read_text());before=json.loads((OUT/'before-filtered.json').read_text());report=json.loads((OUT/'filtered-browser-results.json').read_text());api=json.loads((OUT/'filtered-api-final.json').read_text());groups=env['ids']['archive_groups']
assert len(report['checks'])==17 and all(c['status']=='passed' for c in report['checks'])
fixture={r['id']:(key,r) for key,g in groups.items() for r in g['rows']}
recovered={r['id'] for r in report['recoverResponses'] if r['status']==200};assert recovered and recovered.issubset(fixture)
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 table=lambda name:[dict(r) for r in db.execute(f'SELECT * FROM {name} ORDER BY id')]
 raw=table('raw_data');assert raw==before['main.raw_data'],'raw rows changed'
 raw_by_id={r['id']:r for r in raw}
 for name in ['models','model_specs','metadata_specs','item_url_mappings']:
  assert table(name)==before['main.'+name],name+' changed by recovery'
 rows={r['id']:r for r in table('filtered_items')};original={r['id']:r for r in before['main.filtered_items']}
 old_clean={r['id']:r for r in before['main.cleaned_data']};clean=table('cleaned_data');assert [r for r in clean if r['id'] in old_clean]==list(old_clean.values())
 added=[r for r in clean if r['id'] not in old_clean];assert len(added)==len(recovered),(len(added),len(recovered))
 matches=table('match_results');old_matches={r['id']:r for r in before['main.match_results']}
 assert [r for r in matches if r['id'] in old_matches]==list(old_matches.values()),'existing manual review changed'
 new_matches=[r for r in matches if r['id'] not in old_matches];assert len(new_matches)==len(recovered)
 for fid,(key,fixture_row) in fixture.items():
  row=rows[fid];old=original[fid]
  for field,value in old.items():
   if field not in ['is_recovered','recovered_at']:assert row[field]==value,(fid,field)
  if fid in recovered:
   assert row['is_recovered']==1 and row['recovered_at'] is not None
   matches=[r for r in added if r['raw_data_id']==fixture_row['raw_id'] and r['clean_job_id']==groups[key]['job']];assert len(matches)==1,(fid,matches)
   restored=matches[0];source=raw_by_id[fixture_row['raw_id']]
   for field in ['item_id','item_name','item_url','country_code','platform','month','sales_qty','sales_amount','price','shop_name','brand_raw']:assert restored[field]==source[field],(fid,field)
   assert restored['is_recovered']==1
   match=[m for m in new_matches if m['raw_data_id']==fixture_row['raw_id'] and m['clean_job_id']==groups[key]['job']];assert len(match)==1
   assert match[0]['match_status']==('ignored' if key=='archive' else 'pending'),(key,match[0]['match_status'])
   expected_price=round(source['sales_amount']/source['sales_qty'],2) if source['sales_amount'] is not None and source['sales_qty'] is not None and source['sales_qty']>0 else None
   assert restored['calc_price']==expected_price
  else:assert row==old,('untouched or forbidden record changed',fid)
 for key,group in groups.items():
  remaining={r['id'] for r in rows.values() if r['clean_job_id']==group['job'] and not r['is_recovered']}
  assert api[key]['total']==len(remaining)
  assert {r['id'] for r in api[key]['items']}==remaining,(key,remaining)
 for fid in rows.keys()-fixture.keys():assert rows[fid]==original[fid],'unrelated filtered record changed'
with sqlite3.connect(Path(env['runtime'])/'analytics.db') as db:
 db.row_factory=sqlite3.Row
 for name in ['published_items','published_item_specs']:assert [dict(r) for r in db.execute(f'SELECT * FROM {name} ORDER BY id')]==before['analytics.'+name],'recovery automatically published'
wb=load_workbook(OUT/'filtered-results.xlsx',read_only=True,data_only=True);assert '干扰项过滤' in wb.sheetnames,wb.sheetnames
values=list(wb['干扰项过滤'].iter_rows(values_only=True));headers=list(values[0]);col=headers.index('宝贝ID');exported={str(row[col]) for row in values[1:] if row[col] is not None}
expected={fixture_row['item_id'] for fid,(key,fixture_row) in fixture.items() if key=='archive' and fid not in recovered};assert exported==expected,(exported^expected)
assert (OUT/'filtered-manual.md').read_bytes()==(Path(__file__).resolve().parents[2]/'docs/使用手册.md').read_bytes()
result={'status':'passed','recoveredRows':len(recovered),'newCleanedRows':len(added),'archiveRowsCompared':len(fixture),'allFixtureApiRemainingCountsMatchSql':True,'rawDataUnchanged':len(raw),'existingMatchResultsUnchanged':len(before['main.match_results']),'newMatchedReviewResults':len(new_matches),'restoredArchiveExplicitlyIgnoredBeforeExport':True,'sharedModelsAndSpecsUnchanged':True,'urlMappingsUnchanged':True,'analyticsUnchanged':True,'exportRemainingArchiveExactly':len(expected),'sheets':wb.sheetnames,'repeatedOrForbiddenRecoveryCreatedNoDuplicate':True,'manualDownloadExact':True,'pageErrors':report['pageErrors'],'server500':report['serverErrors']}
(OUT/'filtered-data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));wb.close()
