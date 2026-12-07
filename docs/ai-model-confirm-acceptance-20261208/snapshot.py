import sqlite3,json,tempfile
from pathlib import Path
out=Path(__file__).resolve().parent;env=json.loads((out/'environment.json').read_text());runtime=Path(env['runtime'])
assert str(runtime.resolve()).startswith(str(Path(tempfile.gettempdir()).resolve())) and runtime.name.startswith('luotu-')
result={}
queries={'matches':"SELECT id,clean_job_id,raw_data_id,model_id,match_status,matched_by,match_source,review_note,prev_match_status,is_disabled FROM match_results ORDER BY id",'mappings':'SELECT platform,item_id,model_id,source FROM item_url_mappings ORDER BY id','models':'SELECT id,model_code,category_code,status FROM models ORDER BY id','specs':'SELECT model_id,spec_name,spec_value FROM model_specs ORDER BY id'}
for name,query in queries.items():
 db=sqlite3.connect(runtime/'main.db');db.row_factory=sqlite3.Row;result[name]=[dict(r) for r in db.execute(query)];db.close()
db=sqlite3.connect(runtime/'analytics.db');db.row_factory=sqlite3.Row;result['published']=[dict(r) for r in db.execute('SELECT clean_job_id,match_result_id,model_code,sales_qty FROM published_items ORDER BY id')];db.close()
print(json.dumps(result,ensure_ascii=False))
