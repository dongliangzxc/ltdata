"""Re-runnable DS4.1 transport and failure/edge/isolation regressions (no paid calls)."""
import io
import json
from http.client import IncompleteRead
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, settings
from app.services import llm_service as llm

MESSAGES = [{"role": "user", "content": "你好"}]


def response(content="OK", **extra):
    return {"choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5}, **extra}


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(settings, "LLM_ENABLED", True)
    monkeypatch.setattr(settings, "OPENCODE_API_KEY", SecretStr("test-secret-never-print"))
    monkeypatch.setattr(settings, "LLM_TIMEOUT_SECONDS", 23)
    monkeypatch.setattr(settings, "LLM_MAX_OUTPUT_TOKENS", 4096)


def install_transport(monkeypatch, result):
    calls = []
    class Transport:
        def open(self, request, timeout):
            calls.append((request, timeout))
            if isinstance(result, Exception):
                raise result
            raw = result(request) if callable(result) else result
            return io.BytesIO(raw if isinstance(raw, bytes) else json.dumps(raw).encode())
    monkeypatch.setattr(llm, "build_opener", lambda *args: Transport())
    return calls


def test_success_contract_and_no_mutation(monkeypatch):
    calls = install_transport(monkeypatch, response("答案", usage={"prompt_tokens": 4, "total_tokens": 5, "secret": "no", "completion_tokens": -1}))
    original = json.dumps(MESSAGES)
    result = llm.chat(MESSAGES, max_output_tokens=32)
    assert result.content == "答案" and result.model == llm.MODEL
    assert result.usage == {"prompt_tokens": 4, "total_tokens": 5}
    assert json.dumps(MESSAGES) == original
    req, timeout = calls[0]
    assert timeout == 23 and req.full_url == llm.ENDPOINT
    assert req.get_header("Authorization") == "Bearer test-secret-never-print"
    assert req.get_header("User-agent") == "luotu-data-platform/0.1 (OpenCode API client)"
    assert json.loads(req.data) == {"messages": MESSAGES, "model": "deepseek-v4.1-flash", "max_tokens": 32, "stream": False}
    assert len(calls) == 1


@pytest.mark.parametrize("enabled,key,ready,code", [(False,"",False,"disabled"),(False,"key",False,"disabled"),(True," ",False,"not_configured"),(True,"key",True,None)])
def test_configuration_states(monkeypatch, enabled, key, ready, code):
    monkeypatch.setattr(settings,"LLM_ENABLED",enabled)
    monkeypatch.setattr(settings,"OPENCODE_API_KEY",SecretStr(key))
    calls=install_transport(monkeypatch,response())
    assert llm.connection_status() == {"provider":"opencode-go","model":llm.MODEL,"enabled":enabled,"configured":bool(key.strip()),"ready":ready}
    if code:
        with pytest.raises(llm.LLMError) as exc: llm.chat(MESSAGES)
        assert exc.value.code == code and exc.value.status_code == 503
        assert not calls
    else: assert llm.chat(MESSAGES).content == "OK"
    assert "test-secret-never-print" not in repr(settings)


@pytest.mark.parametrize("status,code,http_status", [(401,"upstream_auth",502),(403,"upstream_auth",502),(402,"quota_exhausted",503),(429,"rate_limited",429),(500,"upstream_error",502),(400,"upstream_error",502),(302,"upstream_error",502)])
def test_http_errors_sanitized_without_retries(monkeypatch,status,code,http_status,caplog):
    calls=install_transport(monkeypatch,HTTPError(llm.ENDPOINT,status,"test-secret-never-print",{},io.BytesIO(b"test-secret-never-print")))
    with pytest.raises(llm.LLMError) as exc: llm.chat(MESSAGES)
    assert exc.value.code==code and exc.value.status_code==http_status
    assert "test-secret-never-print" not in str(exc.value)+caplog.text
    assert len(calls)==1


@pytest.mark.parametrize("error,code,status", [(TimeoutError(),"timeout",504),(URLError(TimeoutError()),"timeout",504),(URLError("test-secret-never-print"),"unavailable",502),(ConnectionResetError(),"unavailable",502)])
def test_network_errors(monkeypatch,error,code,status):
    calls=install_transport(monkeypatch,error)
    with pytest.raises(llm.LLMError) as exc: llm.chat(MESSAGES)
    assert exc.value.code==code and exc.value.status_code==status
    assert "test-secret-never-print" not in str(exc.value) and len(calls)==1


@pytest.mark.parametrize("value", [b"bad json", b"\xff", {}, [], {"choices":[]}, response(" "), response(None), response(22), {"choices":[{"finish_reason":"length","message":{"content":"partial"}}]},response(usage=[]),b"x"*(llm.MAX_RESPONSE_BYTES+1)])
def test_invalid_or_truncated_response(monkeypatch,value):
    install_transport(monkeypatch,value)
    with pytest.raises(llm.LLMError,match="完整有效") as exc: llm.chat(MESSAGES)
    assert exc.value.code=="invalid_response"


@pytest.mark.parametrize("messages", [[],[{"role":"tool","content":"x"}],[{"role":"user","content":" "}],[{"role":"system","content":"x"}],MESSAGES*101,[{"role":"user","content":"x"*32001}],[{"role":"user","content":"x"*16001}]*2,[{"role":"user","content":"x","tools":[]}]] )
def test_invalid_input_never_calls_provider(monkeypatch,messages):
    calls=install_transport(monkeypatch,response())
    with pytest.raises(ValidationError): llm.chat(messages)
    assert not calls


@pytest.mark.parametrize("tokens", [0,-1,4097,True,1.5])
def test_invalid_output_limit(monkeypatch,tokens):
    calls=install_transport(monkeypatch,response())
    with pytest.raises(ValueError): llm.chat(MESSAGES,max_output_tokens=tokens)
    assert not calls


@pytest.mark.parametrize("tokens", [1,4096,None])
def test_valid_boundaries(monkeypatch,tokens):
    calls=install_transport(monkeypatch,response())
    llm.chat([{"role":"user","content":"字"*32000}],max_output_tokens=tokens)
    assert json.loads(calls[0][0].data)["max_tokens"]==(tokens or 4096)


def test_independent_concurrent_calls_no_shared_history(monkeypatch):
    install_transport(monkeypatch,lambda req: response(json.loads(req.data)["messages"][0]["content"]))
    with ThreadPoolExecutor(max_workers=4) as executor:
        answers=list(executor.map(lambda n: llm.chat([{"role":"user","content":str(n)}]).content,range(12)))
    assert answers==list(map(str,range(12)))


def test_redirects_are_not_followed():
    assert llm._NoRedirect().redirect_request(None,None,302,"",{},"https://elsewhere.invalid")==None


@pytest.mark.parametrize("field,value", [("LLM_TIMEOUT_SECONDS",0),("LLM_TIMEOUT_SECONDS",301),("LLM_MAX_OUTPUT_TOKENS",0),("LLM_MAX_OUTPUT_TOKENS",16385)])
def test_config_bounds(field,value):
    with pytest.raises(ValidationError): Settings(_env_file=None,**{field:value})


def test_incomplete_http_transfer_is_sanitized(monkeypatch):
    install_transport(monkeypatch, IncompleteRead(b"test-secret-never-print"))
    with pytest.raises(llm.LLMError) as exc:
        llm.chat(MESSAGES)
    assert exc.value.code == "invalid_response"
    assert "test-secret-never-print" not in str(exc.value)


def test_go_endpoint_never_uses_balance_and_supplied_session_is_stable(monkeypatch):
    calls = install_transport(monkeypatch, response())
    for _ in range(2):
        llm.chat(MESSAGES, session_id="task-123:conversation-1")
    assert len(calls) == 2
    for req, _ in calls:
        assert req.full_url == "https://opencode.ai/inference/go/openai/v1/chat/completions"
        assert req.get_header("X-opencode-session") == "task-123:conversation-1"


def test_standalone_calls_get_distinct_sessions(monkeypatch):
    calls = install_transport(monkeypatch, response())
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _: llm.chat(MESSAGES), range(12)))
    sessions = [req.get_header("X-opencode-session") for req, _ in calls]
    assert len(set(sessions)) == 12
    assert all(sessions)


@pytest.mark.parametrize("session", ["", "a"*129, "line\r\nHeader: injected", "中文", " space", 42])
def test_invalid_sessions_never_call_provider(monkeypatch, session):
    calls = install_transport(monkeypatch, response())
    with pytest.raises(ValueError):
        llm.chat(MESSAGES, session_id=session)
    assert calls == []


@pytest.mark.parametrize("session", ["a", "a"*128, "abc.DEF_12:task-3"])
def test_session_boundaries(monkeypatch, session):
    calls = install_transport(monkeypatch, response())
    llm.chat(MESSAGES, session_id=session)
    assert calls[0][0].get_header("X-opencode-session") == session
