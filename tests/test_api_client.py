import json

import httpx
import pytest

from client import (
    DEFAULT_BASE_URL,
    SOURCE_HEADER,
    USER_AGENT,
    PdfPostApiClient,
    PdfPostApiError,
    normalize_base_url,
    parse_content_disposition_filename,
    validate_api_key,
)

VALID_KEY = "ppk_" + ("A" * 43)


def test_normalize_base_url() -> None:
    assert normalize_base_url() == DEFAULT_BASE_URL
    assert normalize_base_url("https://api.example.com") == "https://api.example.com/api/v1"
    assert normalize_base_url("https://api.example.com/") == "https://api.example.com/api/v1"
    assert normalize_base_url("http://127.0.0.1:8080/api/v1///") == "http://127.0.0.1:8080/api/v1"

    with pytest.raises(ValueError):
        normalize_base_url("ftp://api.example.com")
    with pytest.raises(ValueError):
        normalize_base_url("https://user:pass@api.example.com")
    with pytest.raises(ValueError):
        normalize_base_url("https://api.example.com/api/v1?x=1")


def test_validate_api_key() -> None:
    assert validate_api_key(f"  {VALID_KEY}  ") == VALID_KEY
    with pytest.raises(ValueError):
        validate_api_key("")
    with pytest.raises(ValueError):
        validate_api_key("bad_key")


def test_parse_content_disposition_filename() -> None:
    assert (
        parse_content_disposition_filename("attachment; filename*=UTF-8''CI-2026-%E5%8F%91%E7%A5%A8.pdf")
        == "CI-2026-发票.pdf"
    )
    assert parse_content_disposition_filename('attachment; filename="inv.pdf"') == "inv.pdf"
    assert parse_content_disposition_filename("attachment; filename=plain.pdf") == "plain.pdf"


def test_headers_and_idempotency_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={"ok": True},
            headers={
                "x-request-id": "req-1",
                "x-ratelimit-limit": "45",
                "x-ratelimit-remaining": "44",
                "x-ratelimit-reset": "60",
            },
        )

    client = PdfPostApiClient(
        api_key=VALID_KEY,
        base_url="https://api.pdfpost.app",
        transport=httpx.MockTransport(handler),
    )
    res = client.request_json("POST", "/render", json_body={"a": 1}, idempotency_key="idem-1")
    assert res.data == {"ok": True}
    assert res.meta.request_id == "req-1"
    assert res.meta.rate_limit == {"limit": 45, "remaining": 44, "reset": 60}

    req = seen[0]
    assert str(req.url) == "https://api.pdfpost.app/api/v1/render"
    assert req.headers["authorization"] == f"Bearer {VALID_KEY}"
    assert req.headers["x-pdfpost-source"] == SOURCE_HEADER
    assert req.headers["user-agent"] == USER_AGENT
    assert req.headers["idempotency-key"] == "idem-1"


def test_request_pdf_stream_headers() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"%PDF-1.7",
            headers={
                "content-type": "application/pdf",
                "content-disposition": 'attachment; filename="CI-01.pdf"',
                "x-request-id": "req-pdf",
                "x-template-version-id": "V2",
                "x-page-count": "2",
                "x-render-ms": "35",
                "x-pdf-bytes": "8",
                "x-billed-pdf": "1",
                "x-idempotent-replay": "true",
            },
        )

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    pdf = client.request_pdf("/render", json_body={"templateId": "T1", "data": {}, "output": "stream"})
    assert pdf.bytes == b"%PDF-1.7"
    assert pdf.filename == "CI-01.pdf"
    assert pdf.template_version_id == "V2"
    assert pdf.page_count == 2
    assert pdf.render_ms == 35
    assert pdf.billed_pdf == 1
    assert pdf.idempotent_replay is True


def test_error_hints() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"error": "insufficient_scope", "message": "Missing render", "requiredScope": "render"},
            headers={"x-request-id": "req-err"},
        )

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    with pytest.raises(PdfPostApiError) as exc_info:
        client.request_json("GET", "/workspace")
    err = exc_info.value
    assert err.status == 403
    assert err.code == "insufficient_scope"
    assert err.hint and "render" in err.hint
    assert err.to_structured()["requestId"] == "req-err"


def test_upload_temp_image_strips_auth_on_r2_put() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/render/batch-token"):
            payload = json.loads(request.content.decode())
            assert payload["files"][0]["contentType"] == "image/webp"
            return httpx.Response(
                200,
                json={
                    "batchId": "b1",
                    "batchToken": "tok1",
                    "putExpiresInSecs": 120,
                    "tokenExpiresInSecs": 900,
                    "slots": [
                        {
                            "clientRef": "logo.webp",
                            "fileId": "f1",
                            "key": "tmp:b1/f1.webp",
                            "uploadUrl": "https://r2.example.com/tmp/render/b1/f1.webp?sig=1",
                            "method": "PUT",
                            "requiredHeaders": {"content-type": "image/webp", "content-length": "4"},
                        }
                    ],
                },
            )
        return httpx.Response(200, headers={"etag": '"etag-1"'})

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    res = client.upload_temp_image(data=b"\x01\x02\x03\x04", content_type="image/webp", client_ref="logo.webp")
    assert res.key == "tmp:b1/f1.webp"
    assert res.etag == '"etag-1"'
    assert len(seen) == 2
    assert "authorization" in seen[0].headers
    assert "authorization" not in seen[1].headers
    assert "x-pdfpost-source" not in seen[1].headers


def test_download_artifact_strips_auth_on_r2_get() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            content=b"PK\x03\x04",
            headers={"content-type": "application/zip", "content-disposition": 'attachment; filename="out.zip"'},
        )

    client = PdfPostApiClient(api_key=VALID_KEY, transport=httpx.MockTransport(handler))
    art = client.download_artifact("https://r2.example.com/artifacts/out.zip?sig=1")
    assert art.filename == "out.zip"
    assert art.content_type == "application/zip"
    assert "authorization" not in seen[0].headers
    assert "x-pdfpost-source" not in seen[0].headers
