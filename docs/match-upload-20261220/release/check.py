"""Verify the isolated candidate, the linked test evidence and the approved comparison."""
import hashlib,json,subprocess,sys,os,zipfile
from pathlib import Path

out=Path(os.environ['O'])
here=Path(__file__).resolve().parent
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def git(*args):
    return subprocess.check_output(['git','-c','core.quotePath=false',*args],text=True).strip()
def read(name):
    return (out/name).read_text()
def load(name):
    return json.loads(read(name))
def inputs():
    tracked=git('ls-files','backend','frontend','docs/使用手册.md').splitlines()
    return {name:digest(Path(name)) for name in tracked if Path(name).is_file()}
if sys.argv[1]=='snapshot':
    (out/'inputs.json').write_text(json.dumps(inputs(),ensure_ascii=False,indent=2))
    print('Input snapshot recorded')
    sys.exit()
assert inputs()==load('inputs.json')
subprocess.run([sys.executable,here/'compare.py',out],check=True)
assert '58 passed' in read('focused.log')
front_count=len(list(Path('frontend/src').rglob('*.test.cjs')))
assert front_count>=114 and f'FILES={front_count} FAILED=[]' in read('frontend-tests.log')
assert 'tsc --noEmit exit 0' in read('typescript.log') and 'built in' in read('build.log')
assert '站内手册与文档内容一致' in read('manual.log')
assert digest(out/'evidence/manual.md')==digest(Path('docs/使用手册.md'))
b=load('evidence/browser-results.json')
assert all(b[k] for k in ['template','preview_did_not_write','limited_user_no_product_data','manual_search_download_match'])
assert not any(b[k] for k in ['console_errors','page_errors','server_error_responses'])
assert b['bulk_page_coefficients']==[1500,1500] and b['798_preview']['exception']['upload_row_no']==576
m=load('evidence/mixed.json')
assert all(m[k] for k in ['cancel_unchanged','delayed_response_ignored','invalid_576_visible'])
assert m['mixed_result']==[[1500,98.76],[1500,100]] and not m['errors']
for trace in ['playwright-trace.zip','mixed-trace.zip']:
    with zipfile.ZipFile(out/'evidence'/trace) as z:
        assert z.testzip() is None
assert all(v in read('mysql-rehearsal.log') for v in ['sales_coeff_14_4','decimal(14,4)','9999999999.9999','1500.0000'])
assert not git('diff','--name-only')
print('Verified full regression, targeted tests, browser and database rehearsal')
