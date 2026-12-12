"""Persist SQL evidence and verify all unintended records remained unchanged."""
import json, os, subprocess, sys, sqlite3
from pathlib import Path
CODE = Path(__file__).resolve().parent
OUT = Path(os.environ.get('QA_OUTPUT_DIR', CODE.parents[1] / 'outputs/clean-create-model-default-specs-20261212'))
after = json.loads(subprocess.check_output([sys.executable, str(CODE / 'db-snapshot.py')]))
(OUT/'data-after.json').write_text(json.dumps(after, ensure_ascii=False, indent=2))
before = json.loads((OUT/'data-before.json').read_text())
env = json.loads((OUT/'environment.json').read_text())
assert before['metadata'] == after['metadata']
expected = {env['ids']['headphone']['rows'][0]['id']: ('confirmed', 'QA-CLEAN'), env['ids']['headphone']['rows'][2]['id']: ('model_pending', 'QA-DEFER')}
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
    for old, new in zip(before['matches'], after['matches']):
        assert old['id'] == new['id']
        if new['id'] in expected:
            status, code = expected[new['id']]
            assert new['match_status'] == status
            assert db.execute('SELECT model_code FROM models WHERE id=?', (new['model_id'],)).fetchone()[0] == code
        else: assert old == new, (old, new)
    specs = {code: dict(db.execute('SELECT spec_name,spec_value FROM model_specs WHERE model_id=(SELECT id FROM models WHERE model_code=?)', (code,))) for code in ['QA-H1','QA-EMPTY','QA-CLEAN','QA-DEFER']}
assert specs == {'QA-H1': {'anc':'YES','bluetooth_version':'5.4','wearing_type':'TWS'}, 'QA-EMPTY': {}, 'QA-CLEAN': {'wearing_type':'Headband'}, 'QA-DEFER': {}}
assert after['counts']['models'] - before['counts']['models'] == 4
assert after['counts']['model_specs'] - before['counts']['model_specs'] == 4
for table in ['metadata_specs', 'raw_data', 'clean_jobs', 'match_results']: assert before['counts'][table] == after['counts'][table]
results = json.loads((OUT/'browser-results.json').read_text())
assert len(results['checks']) == 17 and all(c['status']=='passed' for c in results['checks'])
assert results['pageErrors'] == results['serverErrors'] == []
assert (OUT/'manual.md').read_bytes() == (CODE.parents[1]/'docs/使用手册.md').read_bytes()
result = {'status':'passed','browserChecks':17,'newModels':4,'newSpecs':4,'changedMatchRecords':2,'otherMatchesUnchanged':True,'metadataUnchanged':True,'modelSpecs':specs,'manualDownloadExact':True,'deployed':False}
(OUT/'data-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False,indent=2))
