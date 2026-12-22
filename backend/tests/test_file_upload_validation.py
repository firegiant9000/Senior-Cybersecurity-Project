import io

import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.core.config import settings
from app.services import file_upload
from app.services.file_upload import _content_matches_type, sanitize_filename

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    return tmp_path


def make_upload(content: bytes, content_type: str | None, filename="a.csv", size=None):
    headers = Headers({"content-type": content_type}) if content_type else Headers({})
    return UploadFile(file=io.BytesIO(content), filename=filename, size=size, headers=headers)


# --- sanitize_filename ---


def test_sanitize_strips_slashes_backslashes_and_null_bytes():
    assert sanitize_filename("a/b\\c\0d.txt") == "abcd.txt"


def test_sanitize_strips_dot_dot():
    assert sanitize_filename("..report..csv") == "reportcsv"
    assert sanitize_filename("../../etc/passwd") == "etcpasswd"


def test_sanitize_turns_whitespace_into_underscores():
    assert sanitize_filename("  my  file\tname.csv ") == "my_file_name.csv"


def test_sanitize_drops_unsafe_characters():
    assert sanitize_filename("re$port<>*?(1)!.csv") == "report1.csv"


@pytest.mark.parametrize("name", ["", "   ", "///", "..", "$$$"])
def test_sanitize_empty_result_becomes_unnamed(name):
    assert sanitize_filename(name) == "unnamed"


def test_sanitize_truncates_to_200():
    result = sanitize_filename("a" * 300)
    assert result == "a" * 200
    assert sanitize_filename("a" * 200) == "a" * 200


# --- _content_matches_type ---


def test_pdf_magic_accepted():
    assert _content_matches_type(b"%PDF-1.7 body", "application/pdf") is True


def test_pdf_mismatch_refused():
    assert _content_matches_type(b"PK\x03\x04zip", "application/pdf") is False


def test_too_short_body_refused():
    assert _content_matches_type(b"%PD", "application/pdf") is False
    assert _content_matches_type(b"", "application/pdf") is False


def test_xlsx_requires_zip_signature():
    assert _content_matches_type(b"PK\x03\x04rest", XLSX) is True
    assert _content_matches_type(b"%PDF", XLSX) is False


@pytest.mark.parametrize("ctype", ["text/csv", "text/plain", "application/json"])
def test_text_types_accept_any_bytes(ctype):
    assert _content_matches_type(b"\x00\xff anything", ctype) is True
    assert _content_matches_type(b"", ctype) is True


# --- save_upload validation ---


@pytest.mark.parametrize("ctype", [None, "", "image/png", "application/x-sh"])
async def test_save_upload_refuses_missing_or_disallowed_type(upload_dir, ctype):
    with pytest.raises(HTTPException) as exc:
        await file_upload.save_upload(1, make_upload(b"data", ctype))
    assert exc.value.status_code == 400
    assert "not allowed" in exc.value.detail
    assert list(upload_dir.iterdir()) == []


async def test_save_upload_refuses_oversize_read_body(upload_dir, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_BYTES", 10)
    with pytest.raises(HTTPException) as exc:
        await file_upload.save_upload(1, make_upload(b"x" * 11, "text/csv"))
    assert exc.value.status_code == 413
    assert list(upload_dir.iterdir()) == []


async def test_save_upload_refuses_oversize_recorded_size(upload_dir, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_BYTES", 10)
    with pytest.raises(HTTPException) as exc:
        await file_upload.save_upload(1, make_upload(b"x", "text/csv", size=11))
    assert exc.value.status_code == 413
    assert list(upload_dir.iterdir()) == []


async def test_save_upload_refuses_mismatched_content(upload_dir):
    with pytest.raises(HTTPException) as exc:
        await file_upload.save_upload(1, make_upload(b"not a pdf", "application/pdf"))
    assert exc.value.status_code == 400
    assert exc.value.detail == "File content does not match the declared content type."
    assert list(upload_dir.iterdir()) == []


async def test_save_upload_accepts_valid_file_inside_tmp_dir(upload_dir):
    original, stored, size = await file_upload.save_upload(
        3, make_upload(b"a,b\n1,2\n", "text/csv", filename="my file.csv")
    )
    assert original == "my file.csv"
    assert stored.endswith("_my_file.csv")
    assert size == 8
    assert (upload_dir / "3" / stored).read_bytes() == b"a,b\n1,2\n"
