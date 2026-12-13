"""A failed release must never let the old worker overwrite monthly versions."""
def test_readonly_fallback_allows_reads_and_login_but_blocks_every_business_write():
    import importlib.util
    from pathlib import Path
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    path=Path(__file__).resolve().parents[2]/'docs/mapping-month-versions-release-20261213/readonly.py'
    spec=importlib.util.spec_from_file_location('monthly_readonly',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    app=FastAPI();writes=[]
    @app.api_route('/api/url-mappings',methods=['GET','HEAD','OPTIONS','POST','PUT','PATCH','DELETE'])
    def endpoint():writes.append(True);return {'ok':True}
    @app.post('/api/auth/login')
    def login():return {'ok':True}
    module.install_readonly(app);client=TestClient(app)
    for method in ['GET','HEAD','OPTIONS']:assert client.request(method,'/api/url-mappings').status_code==200
    assert client.post('/api/auth/login').status_code==200
    before=len(writes)
    for method in ['POST','PUT','PATCH','DELETE']:assert client.request(method,'/api/url-mappings',json={}).status_code==503
    assert len(writes)==before
