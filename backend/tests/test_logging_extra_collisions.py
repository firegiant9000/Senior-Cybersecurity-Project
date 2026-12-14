"""A log call's extra must not replace core fields or the bound correlation ids."""

import json
import logging

from app.core.logging import JsonFormatter, org_id_ctx, request_id_ctx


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
