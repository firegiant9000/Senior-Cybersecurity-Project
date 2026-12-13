import json
import logging
import sys

import httpx
import pytest

from app.core.logging import (
    JsonFormatter,
    bind_request_context,
    org_id_ctx,
    request_id_ctx,
    safe_http_error,
    user_id_ctx,
)


@pytest.fixture(autouse=True)
def _reset_context():
    """bind_request_context sets context vars; restore them after each test."""
    tokens = [
        (var, var.set(""))
        for var in (request_id_ctx, org_id_ctx, user_id_ctx)
    ]
    yield
    for var, token in tokens:
        var.reset(token)


def _record(msg="hello", args=(), level=logging.INFO, exc_info=None, extra=None):
    return logging.getLogger("test.json").makeRecord(
        "test.json", level, __file__, 1, msg, args, exc_info, extra=extra
    )


def _format(**kwargs) -> dict:
    line = JsonFormatter().format(_record(**kwargs))
    assert "\n" not in line
    return json.loads(line)


def test_output_is_single_line_json_with_core_fields():
    payload = _format(msg="user %s logged in", args=("alice",), level=logging.WARNING)

    assert set(payload) == {"ts", "level", "logger", "msg"}
    assert payload["level"] == "WARNING"
    assert payload["logger"] == "test.json"
    assert payload["msg"] == "user alice logged in"
    assert payload["ts"]


def test_multiline_message_stays_on_one_line():
    line = JsonFormatter().format(_record(msg="a\nb\r\nc"))

    assert "\n" not in line
    assert "\r" not in line
    assert json.loads(line)["msg"] == "a\nb\r\nc"


def test_context_ids_absent_until_bound():
    payload = _format()

    assert "request_id" not in payload
    assert "org_id" not in payload
    assert "user_id" not in payload


def test_context_ids_appear_after_bind_request_context():
    bind_request_context(request_id="req-1", org_id="org-1", user_id="user-1")

    payload = _format()

    assert payload["request_id"] == "req-1"
    assert payload["org_id"] == "org-1"
    assert payload["user_id"] == "user-1"


def test_partial_bind_only_adds_bound_ids():
    bind_request_context(request_id="req-2")

    payload = _format()

    assert payload["request_id"] == "req-2"
    assert "org_id" not in payload
    assert "user_id" not in payload


def test_extra_keys_included():
    payload = _format(extra={"order_id": 42, "source": "unit"})

    assert payload["order_id"] == 42
    assert payload["source"] == "unit"


def test_reserved_and_underscore_attributes_excluded():
    payload = _format(extra={"_private": "x", "visible": "y"})

    assert "_private" not in payload
    assert payload["visible"] == "y"
    for reserved in (
        "name",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
    ):
        assert reserved not in payload


def test_exc_present_with_exc_info_and_absent_without():
    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()

    with_exc = _format(level=logging.ERROR, exc_info=exc_info)
    without_exc = _format(level=logging.ERROR)

    assert "ValueError: boom" in with_exc["exc"]
    assert "Traceback" in with_exc["exc"]
    assert "exc" not in without_exc


def test_non_json_values_rendered_with_str():
    class Thing:
        def __str__(self):
            return "thing-as-str"

    payload = _format(extra={"thing": Thing(), "items": {7}})

    assert payload["thing"] == "thing-as-str"
    assert payload["items"] == "{7}"


def test_safe_http_error_omits_url_and_secret():
    request = httpx.Request("GET", "https://api.example.test/v1/data?key=SECRET")
    response = httpx.Response(500, request=request)
    exc = httpx.HTTPStatusError("server error for url", request=request, response=response)

    result = safe_http_error(exc)

    assert result == "HTTPStatusError (HTTP 500)"
    assert "SECRET" not in result
    assert "api.example.test" not in result
    # Guard the premise: the raw exception text really does carry the URL.
    assert "SECRET" in str(exc) or "SECRET" in str(request.url)


def test_safe_http_error_plain_exception_returns_class_name():
    assert safe_http_error(RuntimeError("secret detail")) == "RuntimeError"
