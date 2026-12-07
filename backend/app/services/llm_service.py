"""DS4.1 transport only. Business workflows must explicitly opt in to calling it."""
from __future__ import annotations

import json
import socket
import re
from uuid import uuid4
from http.client import HTTPException as HTTPClientError
from dataclasses import dataclass
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings

MODEL = "deepseek-v4.1-flash"
ENDPOINT = "https://opencode.ai/inference/go/openai/v1/chat/completions"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class LLMError(Exception):
    def __init__(self, code: str, message: str, status_code: int):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=32000)

    @field_validator("content")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("消息内容不能为空")
        return value


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[Message] = Field(min_length=1, max_length=100)

    @field_validator("messages")
    @classmethod
    def validate_messages(cls, messages: list[Message]) -> list[Message]:
        if sum(len(message.content) for message in messages) > 32000:
            raise ValueError("消息总长度不能超过 32000 字符")
        if not any(message.role == "user" for message in messages):
            raise ValueError("至少需要一条用户消息")
        return messages


@dataclass(frozen=True)
class ChatResult:
    model: str
    content: str
    usage: dict[str, int]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def connection_status() -> dict:
    configured = bool(settings.OPENCODE_API_KEY.get_secret_value().strip())
    return {"provider": "opencode-go", "model": MODEL, "configured": configured,
            "enabled": settings.LLM_ENABLED, "ready": settings.LLM_ENABLED and configured}


def chat(messages: list[dict], *, max_output_tokens: int | None = None,
         session_id: str | None = None) -> ChatResult:
    """Go only; callers reuse session_id within a conversation. No balance fallback."""
    payload = ChatInput(messages=messages)
    if session_id is not None and (
        not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", session_id)
    ):
        raise ValueError("会话标识必须为 1—128 位字母、数字或 . _ : -，且以字母或数字开头")
    request_session = session_id if session_id is not None else str(uuid4())
    if max_output_tokens is not None and (
        type(max_output_tokens) is not int or not 1 <= max_output_tokens <= settings.LLM_MAX_OUTPUT_TOKENS
    ):
        raise ValueError("输出上限必须是 1 到配置上限之间的整数")
    if not settings.LLM_ENABLED:
        raise LLMError("disabled", "模型服务尚未启用", 503)
    key = settings.OPENCODE_API_KEY.get_secret_value().strip()
    if not key:
        raise LLMError("not_configured", "请配置 OPENCODE_API_KEY 并重启后端", 503)
    request = Request(ENDPOINT, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "luotu-data-platform/0.1 (OpenCode API client)",
        "x-opencode-session": request_session,
    }, data=json.dumps({"model": MODEL, "messages": [m.model_dump() for m in payload.messages],
                        "max_tokens": max_output_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
                        "stream": False}, ensure_ascii=False).encode("utf-8"))
    try:
        with build_opener(_NoRedirect()).open(request, timeout=settings.LLM_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        if status in (401, 403):
            raise LLMError("upstream_auth", "请核对 OpenCode Go 密钥、订阅及模型访问权限", 502) from None
        if status == 402:
            raise LLMError("quota_exhausted", "OpenCode Go 订阅不可用或额度不足，请核对订阅状态", 503) from None
        if status == 429:
            raise LLMError("rate_limited", "OpenCode Go 请求限流或额度已达上限，请稍后重试", 429) from None
        raise LLMError("upstream_error", "OpenCode 服务请求失败", 502) from None
    except (TimeoutError, socket.timeout):
        raise LLMError("timeout", "模型请求超时，请稍后重试", 504) from None
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise LLMError("timeout", "模型请求超时，请稍后重试", 504) from None
        raise LLMError("unavailable", "无法连接 OpenCode 服务", 502) from None
    except OSError:
        raise LLMError("unavailable", "无法连接 OpenCode 服务", 502) from None
    except HTTPClientError:
        raise LLMError("invalid_response", "OpenCode 响应传输不完整，请稍后重试", 502) from None
    try:
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("oversized response")
        data = json.loads(raw)
        choice = data["choices"][0]
        content = choice["message"]["content"]
        if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
            raise ValueError("incomplete response")
        usage = data.get("usage")
        if usage is None:
            usage = {}
        if not isinstance(usage, dict):
            raise ValueError("invalid usage")
        safe_usage = {name: usage[name] for name in ("prompt_tokens", "completion_tokens", "total_tokens")
                      if type(usage.get(name)) is int and usage[name] >= 0}
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError):
        raise LLMError("invalid_response", "模型未返回完整有效的文本，请调整输出上限或稍后重试", 502) from None
    return ChatResult(model=MODEL, content=content, usage=safe_usage)
