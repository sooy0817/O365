import hashlib
import os
import re
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from typing import Any, Iterator


TRUE_VALUES = {"1", "true", "yes", "on"}
SENSITIVE_KEYS = {
    "access_token",
    "authorization",
    "client_secret",
    "link_code",
    "refresh_token",
    "secret",
    "token",
}
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BEARER_PATTERN = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/-]+=*")


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in TRUE_VALUES


@dataclass(frozen=True)
class LangfuseSettings:
    enabled: bool
    configured: bool
    capture_content: bool
    environment: str


def get_langfuse_settings() -> LangfuseSettings:
    enabled = _env_flag("LANGFUSE_ENABLED")
    configured = bool(
        os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")
    )
    return LangfuseSettings(
        enabled=enabled,
        configured=configured,
        capture_content=_env_flag("LANGFUSE_CAPTURE_CONTENT"),
        environment=os.getenv("LANGFUSE_TRACING_ENVIRONMENT", "development"),
    )


def is_langfuse_active() -> bool:
    settings = get_langfuse_settings()
    return settings.enabled and settings.configured


def anonymize_identifier(value: str) -> str:
    salt = os.getenv("LANGFUSE_ID_SALT", "o365-local")
    digest = hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()
    return digest[:16]


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if key.lower() in SENSITIVE_KEYS else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, tuple):
        return tuple(sanitize(item) for item in value)
    if isinstance(value, str):
        value = EMAIL_PATTERN.sub("[EMAIL]", value)
        return BEARER_PATTERN.sub("Bearer [REDACTED]", value)
    return value


class TraceHandle:
    def __init__(self, span: Any | None = None):
        self.span = span

    def update(self, **kwargs: Any) -> None:
        if self.span is None:
            return
        try:
            self.span.update(**sanitize(kwargs))
        except Exception as error:
            print("[Langfuse Update Error]", error)

    def set_output(self, output: Any, metadata: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {
            "output": sanitize(output),
        }
        if metadata:
            payload["metadata"] = sanitize(metadata)
        self.update(**payload)

    def event(self, name: str, **data: Any) -> None:
        self.update(metadata={name: sanitize(data)})

@contextmanager
def trace_request(
    *,
    name: str,
    user_id: str,
    session_id: str,
    input_data: Any,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
) -> Iterator[TraceHandle]:
    settings = get_langfuse_settings()
    if not (settings.enabled and settings.configured):
        yield TraceHandle()
        return

    stack = ExitStack()
    try:
        from langfuse import get_client, propagate_attributes

        client = get_client()
        safe_input = (
            sanitize(input_data)
            if settings.capture_content
            else {"content": "[REDACTED]", "length": len(str(input_data))}
        )
        safe_metadata = sanitize(metadata or {})
        safe_metadata["capture_content"] = settings.capture_content

        stack.enter_context(
            propagate_attributes(
                user_id=anonymize_identifier(user_id),
                session_id=anonymize_identifier(session_id),
                metadata=safe_metadata,
                tags=tags or [],
                trace_name=name,
            )
        )
        span = stack.enter_context(
            client.start_as_current_observation(
                name=name,
                as_type="agent",
                input=safe_input,
                metadata=safe_metadata,
            )
        )
    except Exception as error:
        print("[Langfuse Trace Error]", error)
        stack.close()
        yield TraceHandle()
        return

    try:
        yield TraceHandle(span)
    finally:
        try:
            stack.close()
        except Exception as error:
            print("[Langfuse Close Error]", error)


@contextmanager
def trace_step(
    *,
    name: str,
    input_data: Any | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
) -> Iterator[TraceHandle]:
    settings = get_langfuse_settings()
    if not (settings.enabled and settings.configured):
        yield TraceHandle()
        return

    stack = ExitStack()
    try:
        from langfuse import get_client

        client = get_client()

        if input_data is None:
            safe_input = None
        elif settings.capture_content:
            safe_input = sanitize(input_data)
        else:
            safe_input = {
                "content": "[REDACTED]",
                "length": len(str(input_data)),
            }

        safe_metadata = sanitize(metadata or {})
        safe_metadata["capture_content"] = settings.capture_content
        if tags:
            safe_metadata["tags"] = tags

        span = stack.enter_context(
            client.start_as_current_observation(
                name=name,
                as_type="span",
                input=safe_input,
                metadata=safe_metadata,
            )
        )
    except Exception as error:
        print("[Langfuse Step Trace Error]", error)
        stack.close()
        yield TraceHandle()
        return

    try:
        yield TraceHandle(span)

    except Exception as error:
        safe_message = str(sanitize(str(error)))[:1000]
        try:
            span.update(
                output={
                    "success": False,
                    "error_type": type(error).__name__,
                    "message": safe_message,
                },
                level="ERROR",
                status_message=safe_message,
            )
        except Exception as update_error:
            print("[Langfuse Step Error Update Error]", update_error)
        raise

    finally:
        try:
            stack.close()
        except Exception as error:
            print("[Langfuse Step Close Error]", error)

def get_langchain_callbacks() -> list[Any]:
    settings = get_langfuse_settings()
    if not (settings.enabled and settings.configured):
        return []
    if not settings.capture_content:
        return []

    try:
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler(public_key=os.getenv("LANGFUSE_PUBLIC_KEY"))]
    except Exception as error:
        print("[Langfuse Callback Error]", error)
        return []


def get_langchain_config(
    *,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config: dict[str, Any] = {}
    callbacks = get_langchain_callbacks()
    if callbacks:
        config["callbacks"] = callbacks
    if tags:
        config["tags"] = tags
    if metadata:
        config["metadata"] = sanitize(metadata)
    return config


def flush_langfuse() -> None:
    if not is_langfuse_active():
        return
    try:
        from langfuse import get_client

        get_client().flush()
    except Exception as error:
        print("[Langfuse Flush Error]", error)
