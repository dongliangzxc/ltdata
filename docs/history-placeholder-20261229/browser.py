import os, sys, json, sqlite3, time, subprocess, socket
from pathlib import Path
from urllib.request import urlopen
from openpyxl import load_workbook
here=Path(__file__).resolve().parent
root=here.parents[1]
out=Path(os.environ.get("QA_OUTPUT_DIR",root/"outputs/history-placeholder-20261229")).resolve()
os.environ['QA_OUTPUT_DIR']=str(out)
port=int(os.getenv("QA_PORT","8279"))
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('127.0.0.1',port))
with (out/'server.log').open('w') as log:
    server=subprocess.Popen([sys.executable,here/'server.py'],env=os.environ,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            if server.poll() is not None:
                raise RuntimeError('See server.log')
            try:
                if urlopen(f'http://127.0.0.1:{port}/health',timeout=2).status==200:
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError('timeout')
        if '--preview' in sys.argv:
            print(f'http://127.0.0.1:{port}/historical',flush=True)
            server.wait()
        else:
            with (out/'browser.log').open('w') as stream:
                subprocess.run(['node',here/'browser.cjs'],env=os.environ,check=True,stdout=stream,stderr=subprocess.STDOUT)
            runtime=Path(json.loads((out/'environment.json').read_text())['runtime'])
            assert runtime.name.startswith('history-air-')
            with sqlite3.connect(f"file:{runtime}/main.db?mode=ro",uri=True) as db:
                history=db.execute('select count(*),count(model_id),sum(sales_qty) from historical_mappings').fetchone()
                assert history==(602,1,1204),history
                jobs=db.execute('select status,success_rows,created_rows,updated_rows,error_rows from historical_import_jobs order by id').fetchall()
                assert jobs==[('done',602,602,0,0),('done',3,0,3,1)],jobs
                assert db.execute("select count(*) from models where category_code='air'").fetchone()==(6,)
                results=db.execute("""select c.item_id,c.brand_std,m.match_status,m.match_source,p.model_code
                  from cleaned_data c join match_results m on c.raw_data_id=m.raw_data_id and c.clean_job_id=m.clean_job_id
                  left join models p on m.model_id=p.id order by c.item_id""").fetchall()
                print(results)
                assert results[0][1:3]==('SETBRAND','pending') and results[0][-1] is None
                assert results[1][2:]==('matched','historical','AIR900') and results[2][2]=='pending'
                book=load_workbook(out/'export.xlsx',read_only=True)
                exported=list(book.active.values)
                assert len(exported)==603 and all(r[7:9]==(None,None) for r in exported[1:])
                assert sum(r[4]=='AUDIT' for r in exported[1:])==41
                assert (out/'manual.md').read_bytes()==(root/'docs/使用手册.md').read_bytes()
                (out/'sql.json').write_text(json.dumps(dict(history=history,jobs=jobs,results=results,export=len(exported)-1,manualEqual=True),indent=2))
                print("PASS SQL, export, manual")
    finally:
        server.terminate();server.wait(timeout=20)
