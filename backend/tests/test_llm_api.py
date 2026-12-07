"""Actual middleware and router permission regressions on an isolated database."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from pydantic import SecretStr

from app import main
from app.core.config import settings
from app.core.security import create_access_token
from app.models.database import Base, get_db
from app.models.schemas import User
from app.api import llm_api
from app.services.llm_service import ChatResult, LLMError


@pytest.fixture
def client(monkeypatch):
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine)
    with Session() as db:
        for username,admin,active,permissions in [("llm_admin",1,1,[]),("llm_user",0,1,["processing_workbench","product_management","data_management"]),("llm_disabled",1,0,[])]:
            db.add(User(username=username,hashed_password="unused",is_admin=admin,is_active=active,permissions=permissions))
        db.commit()
    def isolated_db():
        with Session() as db: yield db
    monkeypatch.setattr(main,"SessionLocal",Session)
    monkeypatch.setattr(main.app,"dependency_overrides",{get_db:isolated_db})
    monkeypatch.setattr(settings,"LLM_ENABLED",False)
    monkeypatch.setattr(settings,"OPENCODE_API_KEY",SecretStr(""))
    yield TestClient(main.app,raise_server_exceptions=True)
    engine.dispose()


def headers(user): return {"Authorization":"Bearer "+create_access_token(user)}


@pytest.mark.parametrize("user,status",[(None,401),("llm_user",403),("llm_disabled",401),("missing",401)])
@pytest.mark.parametrize("method,path",[("get","/api/llm/status"),("post","/api/llm/check")])
def test_permission_boundaries(client,monkeypatch,user,status,method,path):
    def forbidden(*args,**kwargs): raise AssertionError("unauthorized upstream call")
    monkeypatch.setattr(llm_api,"chat",forbidden)
    r=getattr(client,method)(path,headers=headers(user) if user else {})
    assert r.status_code==status


def test_admin_status_is_local_and_secret_free(client,monkeypatch):
    monkeypatch.setattr(settings,"OPENCODE_API_KEY",SecretStr("test-secret"))
    def forbidden(*args,**kwargs): raise AssertionError("status must not invoke provider")
    original_chat = llm_api.chat
    monkeypatch.setattr(llm_api,"chat",forbidden)
    r=client.get("/api/llm/status",headers=headers("llm_admin"))
    assert r.status_code==200 and r.json()["configured"] and not r.json()["ready"]
    assert "test-secret" not in r.text
    monkeypatch.setattr(llm_api,"chat",original_chat)
    assert client.post("/api/llm/check",headers=headers("llm_admin")).status_code==503


def test_check_uses_fixed_prompt_ignores_business_payload(client,monkeypatch):
    calls=[]
    def check(messages,**kwargs):
        calls.append((messages,kwargs))
        return ChatResult("deepseek-v4.1-flash","OK",{"total_tokens":5})
    monkeypatch.setattr(llm_api,"chat",check)
    r=client.post("/api/llm/check",json={"messages":[{"content":"business data"}]},headers=headers("llm_admin"))
    assert r.json()=={"connected":True,"model":"deepseek-v4.1-flash","content":"OK","usage":{"total_tokens":5}}
    assert calls==[([{"role":"user","content":"Write a Python function named ping that returns the string OK. Return only the code."}],{"max_output_tokens":512})]


@pytest.mark.parametrize("status,code",[(502,"upstream_auth"),(503,"not_configured"),(429,"rate_limited"),(504,"timeout")])
def test_router_error_contract(client,monkeypatch,status,code):
    def fail(*args,**kwargs): raise LLMError(code,"safe message",status)
    monkeypatch.setattr(llm_api,"chat",fail)
    r=client.post("/api/llm/check",headers=headers("llm_admin"))
    assert r.status_code==status and r.json()=={"detail":{"code":code,"message":"safe message"}}
