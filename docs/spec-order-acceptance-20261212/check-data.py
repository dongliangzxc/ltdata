"""Confirm only deliberately exercised fixtures changed in the isolated database."""
import json
import os
import subprocess
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[2]
out=Path(os.environ.get('QA_OUTPUT_DIR',str(root/'outputs/spec-order-20261212')))
after=json.loads(subprocess.check_output([sys.executable,str(Path(__file__).with_name('db-snapshot.py'))]))
(out/'data-after.json').write_text(json.dumps(after,ensure_ascii=False,indent=2))
before=json.loads((out/'data-before.json').read_text())
info=json.loads((out/'environment.json').read_text())
index=lambda rows:{r['id']:r for r in rows}
b,a=index(before['metadata_specs']),index(after['metadata_specs'])
assert b.keys()==a.keys(), 'Temporary metadata was not deleted'
changed_metadata=[{'before':b[id],'after':a[id]} for id in b if b[id]!=a[id]]
assert {(r['after']['category_code'],r['after']['spec_name']) for r in changed_metadata}=={('tablet','anc'),('headphone','anc')}
b,a=index(before['model_specs']),index(after['model_specs'])
assert all(a.get(id)==r for id,r in b.items()), 'Existing model specifications changed'
new_specs=[r for id,r in a.items() if id not in b]
assert {(r['spec_name'],r['spec_value']) for r in new_specs}=={('处理器','CPU'),('屏幕尺寸','11')}
b,a=index(before['match_results']),index(after['match_results'])
assert b.keys()==a.keys()
changes=[{'before':b[id],'after':a[id]} for id in b if b[id]!=a[id]]
assert [r['after']['id'] for r in changes]==[info['ids']['main']['rows'][5]['id']]
assert changes[0]['after']['match_status']=='model_pending'
result={'metadata_changes':changed_metadata,'new_model_specs':new_specs,'intentional_workflow_changes':changes,'all_other_metadata_unchanged':True,'existing_model_specs_unchanged':True,'all_other_match_states_unchanged':True}
(out/'data-consistency.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print('Isolated metadata/model values and match state consistency verified')
