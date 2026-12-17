"""A log call's extra must not replace core fields or the bound correlation ids."""

import json
import logging
import uuid

from app.core.logging import JsonFormatter, org_id_ctx, request_id_ctx, user_id_ctx


def _format(extra):
    record = logging.getLogger("t").makeRecord(
        "t", logging.INFO, __file__, 1, "hi", (), None, extra=extra
    )
    return json.loads(JsonFormatter().format(record))


def test_colliding_extras_are_kept_under_a_prefix():
    request_token, org_token = request_id_ctx.set("req-1"), org_id_ctx.set("7")
    try:
        out = _format({"request_id": "spoofed", "org_id": 9, "level": "DEBUG", "assets": 3})
    finally:
        request_id_ctx.reset(request_token)
        org_id_ctx.reset(org_token)

    assert (out["request_id"], out["org_id"], out["level"]) == ("req-1", "7", "INFO")
    assert (out["extra_request_id"], out["extra_org_id"]) == ("spoofed", 9)
    assert (out["extra_level"], out["assets"]) == ("DEBUG", 3)


def test_background_job_org_id_keeps_its_name_when_no_context_is_bound():
    assert _format({"org_id": 9})["org_id"] == 9


def test_extra_equal_to_context_id_is_not_renamed_for_int_and_uuid():
    ident = uuid.uuid4()
    org_token, user_token = org_id_ctx.set("7"), user_id_ctx.set(str(ident))
    try:
        out = _format({"org_id": 7, "user_id": ident})
    finally:
        org_id_ctx.reset(org_token)
        user_id_ctx.reset(user_token)

    assert out["org_id"] == 7
    assert out["user_id"] == str(ident)
    assert "extra_org_id" not in out
    assert "extra_user_id" not in out


def test_extra_differing_from_context_id_is_still_renamed_for_int():
    org_token = org_id_ctx.set("7")
    try:
        out = _format({"org_id": 8})
    finally:
        org_id_ctx.reset(org_token)

    assert out["org_id"] == "7"
    assert out["extra_org_id"] == 8
