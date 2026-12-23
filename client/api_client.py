from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import unquote, urlparse, urlunparse

import httpx

PACKAGE_NAME = "dify-plugin-pdfpost"
PACKAGE_VERSION = "0.1.0"
USER_AGENT = f"PDFPost-Agent/{PACKAGE_NAME}/{PACKAGE_VERSION}"
SOURCE_HEADER = "agent"
DEFAULT_BASE_URL = "https://api.pdfpost.app/api/v1"
DEFAULT_TIMEOUT_SECONDS = 60.0
MAX_TEMP_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MiB

_API_KEY_RE = re.compile(r"^ppk_[A-Za-z0-9_-]{43}$")


def normalize_base_url(raw: str | None = None) -> str:
    value = (raw or DEFAULT_BASE_URL).strip()
    if not value:
        return DEFAULT_BASE_URL

    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid PDFPost base_url '{value}'. Must be an http(s) URL.")
    if parsed.username or parsed.password:
        raise ValueError("PDFPost base_url must not include embedded credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("PDFPost base_url must not include a query string or fragment.")

    path = parsed.path.rstrip("/")
    if not path:
        path = "/api/v1"
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


def validate_api_key(raw: str | None) -> str:
    key = (raw or "").strip()
    if not key:
        raise ValueError("PDFPost API key is required.")
    if not _API_KEY_RE.match(key):
        raise ValueError(
            "Invalid PDFPost API key format. Expected `ppk_` followed by 43 base64url characters (47 total)."
        )
    return key


def assert_safe_http_url(raw_url: str, label: str) -> str:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid {label}: expected an absolute http(s) URL.")
    return raw_url.strip()


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    stripped = value.strip()
    if re.fullmatch(r"-?\d+", stripped):
        return int(stripped)
    return None


def _parse_retry_after(value: str | None) -> int | None:
    if not value:
        return None
    stripped = value.strip()
    seconds = _parse_int(stripped)
    if seconds is not None:
        return max(0, seconds)
    try:
        dt = parsedate_to_datetime(stripped)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0, int(delta + 0.999))
    except Exception:
        return None


def parse_content_disposition_filename(header: str | None) -> str | None:
    if not header:
        return None
    ext_match = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", header)
    if ext_match:
        return unquote(ext_match.group(1).strip())
    quoted = re.search(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', header, flags=re.IGNORECASE)
    if quoted:
        return re.sub(r"\\(.)", r"\1", quoted.group(1))
    plain = re.search(r"filename\s*=\s*([^;]+)", header, flags=re.IGNORECASE)
    if plain:
        return plain.group(1).strip().strip('"')
    return None


def format_error_hint(code: str, status: int, body: dict[str, Any]) -> str | None:
    if code in ("unauthorized", "invalid_api_key"):
        return "Check that your PDFPost API key is correct and belongs to this deployment."
    if code == "api_key_revoked":
        return "This API key was revoked or its workspace was deleted. Create a new key in the PDFPost console."
    if code == "api_key_expired":
        return "This API key has expired. Create a new key in the PDFPost console."
    if code == "insufficient_scope":
        required = body.get("requiredScope") or "the required scope"
        return f"Add scope `{required}` to this API key in the PDFPost console (Settings -> API Keys)."
    if code == "plan_email_not_supported":
        return "Email templates and delivery require a Pro or Business plan. Upgrade in the PDFPost console."
    if code in ("rate_limit_exceeded", "preview_rate_limit_exceeded"):
        retry = body.get("retryAfterSecs")
        if isinstance(retry, (int, float)):
            return f"Wait {int(retry)} second(s) before retrying."
        return "Wait for the rate-limit window to reset before retrying."
    if code in (
        "template_disabled",
        "email_template_disabled",
        "email_template_has_no_active_version",
        "template_has_no_active_version",
    ):
        return "Rendering and delivery require an enabled template with a published active version."
    if code == "template_version_not_published":
        return "Only published/active versions can be rendered or delivered. Omit version_id to use the active version."
    if code == "not_found":
        return "Resource not found in this workspace. Verify the ID using the list tool."
    if code in ("invalid_template_params", "invalid_render_params"):
        return "Fix the request parameters described above; validation failures consume zero quota."
    if code == "schema_validation_failed":
        return "Fix the data fields listed in the error response; schema validation failures consume zero quota."
    if code == "variable_schema_conflict":
        return "An email variable conflicts with an attachment variable. Rename it or set attachment slot dataPath."
    if code == "batch_limit_exceeded":
        return "Reduce items/recipients to at most your plan maxBatchSize (Free 10 / Pro 100 / Business 200)."
    if code in ("quota_exceeded", "template_quota_exceeded", "mail_channel_quota_exceeded"):
        return "Workspace quota is exhausted for the current billing cycle. Check get_workspace or upgrade."
    if code == "attachment_pdf_not_published":
        return "Every attachment pdfTemplateId must refer to an enabled PDF template with a published version."
    if code == "attachments_size_exceeded":
        return "Rendered PDF attachments exceed the 18 MiB combined limit."
    if code == "recipient_limit_exceeded":
        return "A single email allows at most 11 recipients total (to + up to 10 cc)."
    if code == "invalid_deliver_routing":
        return "Specify only one of channel_id or routing_rule_id, or omit both to use the template default binding."
    if code == "email_template_routing_required":
        return "Bind the email template to a mail channel or routing rule in the PDFPost console."
    if code == "render_batch_token_invalid":
        return "The batch_token is invalid or expired. Upload the temporary image again to get a fresh batchToken."
    if code in (
        "temp_asset_invalid_webp",
        "temp_asset_etag_mismatch",
        "temp_asset_too_large",
        "temp_asset_protocol_forbidden",
    ):
        return (
            "Temporary render images must be static image/webp or image/svg+xml (<= 5 MiB) "
            "uploaded via upload_temp_image and referenced as tmp:{batchId}/{fileId}.{webp|svg}."
        )
    if code == "asset_storage_not_configured":
        return "R2 object storage is not configured on this PDFPost API deployment. Use output='stream'."
    if code == "artifact_write_failed":
        return "PDFPost rendered the PDF but failed to write the artifact; quota reservation was released."
    if code == "idempotency_key_payload_mismatch":
        return "This idempotency_key was already used with a different payload or output mode. Use a new key."
    if status == 401:
        return "Verify your PDFPost API key."
    if status == 403:
        return "Your API key scope or plan does not allow this action."
    if status == 429:
        return "Rate limit exceeded; honor retryAfterSecs before retrying."
    return None


@dataclass
class UpstreamMeta:
    http_status: int
    request_id: str | None = None
    rate_limit: dict[str, int | None] | None = None
    retry_after_secs: int | None = None


def parse_upstream_meta(status: int, headers: httpx.Headers) -> UpstreamMeta:
    request_id = (headers.get("x-request-id") or "").strip() or None
    limit = _parse_int(headers.get("x-ratelimit-limit"))
    remaining = _parse_int(headers.get("x-ratelimit-remaining"))
    reset = _parse_int(headers.get("x-ratelimit-reset"))
    rate_limit = None
    if limit is not None or remaining is not None or reset is not None:
        rate_limit = {"limit": limit, "remaining": remaining, "reset": reset}
    retry_after_secs = _parse_retry_after(headers.get("retry-after"))
    return UpstreamMeta(
        http_status=status,
        request_id=request_id,
        rate_limit=rate_limit,
        retry_after_secs=retry_after_secs,
    )


class PdfPostApiError(Exception):
    def __init__(self, status: int, body: Any, meta: UpstreamMeta) -> None:
        record = body if isinstance(body, dict) else {}
        self.status = status
        self.code = str(record.get("error") or f"http_{status}")
        raw_message = str(record.get("message") or f"PDFPost API returned HTTP {status}.")
        self.body = body
        self.meta = meta
        self.hint = format_error_hint(self.code, status, record)
        parts = [f"PDFPost API error (HTTP {status}, {self.code}): {raw_message}"]
        if meta.request_id:
            parts.append(f"[requestId={meta.request_id}]")
        if self.hint:
            parts.append(f"Hint: {self.hint}")
        super().__init__(" ".join(parts))

    def to_structured(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.body) if isinstance(self.body, dict) else {
            "error": self.code,
            "message": str(self),
        }
        out["httpStatus"] = self.status
        if self.meta.request_id and "requestId" not in out:
            out["requestId"] = self.meta.request_id
        if self.meta.rate_limit:
            out["rateLimit"] = self.meta.rate_limit
        if self.meta.retry_after_secs is not None:
            out["retryAfterSecs"] = self.meta.retry_after_secs
        if self.hint:
            out["hint"] = self.hint
        return out


class PdfPostTransportError(Exception):
    def __init__(self, kind: str, message: str, meta: UpstreamMeta | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.meta = meta


@dataclass
class JsonResponse:
    status: int
    data: Any
    meta: UpstreamMeta
    headers: httpx.Headers


@dataclass
class PdfResponse:
    bytes: bytes
    content_type: str
    meta: UpstreamMeta
    template_version_id: str | None = None
    render_ms: int | None = None
    page_count: int | None = None
    pdf_bytes: int | None = None
    billed_pdf: int | None = None
    idempotent_replay: bool = False
    filename: str | None = None


@dataclass
class TempImageUploadResult:
    batch_id: str
    batch_token: str
    key: str
    file_id: str
    client_ref: str
    content_type: str
    content_length: int
    etag: str | None = None
    put_expires_in_secs: int | None = None
    token_expires_in_secs: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "batchId": self.batch_id,
            "batchToken": self.batch_token,
            "key": self.key,
            "fileId": self.file_id,
            "clientRef": self.client_ref,
            "contentType": self.content_type,
            "contentLength": self.content_length,
        }
        if self.etag is not None:
            data["etag"] = self.etag
        if self.put_expires_in_secs is not None:
            data["putExpiresInSecs"] = self.put_expires_in_secs
        if self.token_expires_in_secs is not None:
            data["tokenExpiresInSecs"] = self.token_expires_in_secs
        return data


@dataclass
class DownloadedArtifact:
    bytes: bytes
    content_type: str
    filename: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class PdfPostApiClient:
    """Thin HTTP client for PDFPost Open API (/api/v1/*)."""

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self._api_key = validate_api_key(api_key)
        self.timeout_seconds = timeout_seconds
        self._http_client = http_client
        self._transport = transport

    def _build_client(self, timeout_seconds: float | None = None, follow_redirects: bool = False) -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        client = httpx.Client(
            timeout=timeout_seconds or self.timeout_seconds,
            follow_redirects=follow_redirects,
            transport=self._transport,
        )
        return client, True

    def _api_headers(self, accept: str, idempotency_key: str | None = None, has_body: bool = False) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": accept,
            "X-PDFPost-Source": SOURCE_HEADER,
            "User-Agent": USER_AGENT,
        }
        if has_body:
            headers["Content-Type"] = "application/json"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def _clean_query(self, query: dict[str, Any] | None) -> dict[str, str]:
        if not query:
            return {}
        return {k: str(v) for k, v in query.items() if v is not None and v != ""}

    def _raise_for_status(self, response: httpx.Response, meta: UpstreamMeta) -> None:
        if 200 <= response.status_code < 300:
            return
        text = response.text.strip()
        body: Any
        if text:
            try:
                body = response.json()
            except ValueError:
                body = {"error": f"http_{response.status_code}", "message": text[:2000]}
        else:
            body = {
                "error": f"http_{response.status_code}",
                "message": response.reason_phrase or f"PDFPost API returned HTTP {response.status_code}.",
            }
        raise PdfPostApiError(response.status_code, body, meta)

    def request_json(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        json_body: Any = None,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> JsonResponse:
        if not path.startswith("/"):
            raise ValueError("API path must start with '/'.")
        url = f"{self.base_url}{path}"
        has_body = json_body is not None
        headers = self._api_headers("application/json", idempotency_key=idempotency_key, has_body=has_body)
        client, owns = self._build_client(timeout_seconds=timeout_seconds, follow_redirects=False)
        try:
            response = client.request(
                method,
                url,
                params=self._clean_query(query),
                json=json_body if has_body else None,
                headers=headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise PdfPostTransportError("timeout", f"PDFPost API timed out: {exc}") from exc
        except httpx.RequestError as exc:
            raise PdfPostTransportError("network", f"Could not reach PDFPost API: {exc}") from exc
        finally:
            if owns:
                client.close()

        meta = parse_upstream_meta(response.status_code, response.headers)
        self._raise_for_status(response, meta)
        if response.status_code == 204 or not response.text.strip():
            return JsonResponse(status=response.status_code, data={}, meta=meta, headers=response.headers)

        content_type = (response.headers.get("content-type") or "").lower()
        stripped = response.text.lstrip()
        if "json" not in content_type and not stripped.startswith(("{", "[")):
            raise PdfPostTransportError(
                "invalid_response",
                f"Expected JSON from PDFPost API but received {content_type or 'unknown content type'}.",
                meta,
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise PdfPostTransportError("invalid_response", "PDFPost API returned malformed JSON.", meta) from exc
        return JsonResponse(status=response.status_code, data=data, meta=meta, headers=response.headers)

    def request_pdf(
        self,
        path: str,
        *,
        json_body: Any,
        idempotency_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> PdfResponse:
        if not path.startswith("/"):
            raise ValueError("API path must start with '/'.")
        url = f"{self.base_url}{path}"
        headers = self._api_headers("application/pdf", idempotency_key=idempotency_key, has_body=True)
        client, owns = self._build_client(timeout_seconds=timeout_seconds, follow_redirects=False)
        try:
            response = client.request(
                "POST",
                url,
                json=json_body,
                headers=headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise PdfPostTransportError("timeout", f"PDFPost API timed out: {exc}") from exc
        except httpx.RequestError as exc:
            raise PdfPostTransportError("network", f"Could not reach PDFPost API: {exc}") from exc
        finally:
            if owns:
                client.close()

        meta = parse_upstream_meta(response.status_code, response.headers)
        self._raise_for_status(response, meta)
        content_type = (response.headers.get("content-type") or "").lower()
        if "application/pdf" not in content_type:
            raise PdfPostTransportError(
                "invalid_response",
                f"Expected application/pdf from PDFPost API but received {content_type or 'unknown content type'}.",
                meta,
            )
        if not response.content:
            raise PdfPostTransportError("invalid_response", "PDFPost API returned an empty PDF body.", meta)

        return PdfResponse(
            bytes=response.content,
            content_type="application/pdf",
            meta=meta,
            template_version_id=(response.headers.get("x-template-version-id") or "").strip() or None,
            render_ms=_parse_int(response.headers.get("x-render-ms")),
            page_count=_parse_int(response.headers.get("x-page-count")),
            pdf_bytes=_parse_int(response.headers.get("x-pdf-bytes")),
            billed_pdf=_parse_int(response.headers.get("x-billed-pdf")),
            idempotent_replay=(response.headers.get("x-idempotent-replay") or "").strip().lower() == "true",
            filename=parse_content_disposition_filename(response.headers.get("content-disposition")),
        )

    def upload_temp_image(
        self,
        *,
        data: bytes,
        content_type: str,
        client_ref: str = "upload",
        existing_batch_token: str | None = None,
        timeout_seconds: float | None = None,
    ) -> TempImageUploadResult:
        mime = content_type.strip().lower()
        if mime not in ("image/webp", "image/svg+xml"):
            raise ValueError(
                f"Unsupported temporary image content_type '{content_type}'. "
                "Only image/webp (static) and image/svg+xml are allowed."
            )
        size = len(data)
        if size < 1 or size > MAX_TEMP_IMAGE_BYTES:
            raise ValueError(
                f"Temporary image size must be between 1 and {MAX_TEMP_IMAGE_BYTES} bytes (5 MiB); got {size}."
            )

        safe_ref = (client_ref.strip() or "upload")[:120]
        body: dict[str, Any] = {
            "files": [
                {
                    "clientRef": safe_ref,
                    "contentType": mime,
                    "contentLength": size,
                }
            ]
        }
        if existing_batch_token:
            body["existingBatchToken"] = existing_batch_token

        token_res = self.request_json("POST", "/render/batch-token", json_body=body, timeout_seconds=timeout_seconds)
        payload = token_res.data if isinstance(token_res.data, dict) else {}
        slots = payload.get("slots") or []
        slot = slots[0] if slots else None
        if not isinstance(slot, dict) or not slot.get("uploadUrl") or not slot.get("key"):
            raise PdfPostTransportError(
                "invalid_response",
                "PDFPost batch-token response did not contain a valid upload slot and key.",
                token_res.meta,
            )

        upload_url = assert_safe_http_url(str(slot["uploadUrl"]), "presigned uploadUrl")
        put_headers = {str(k): str(v) for k, v in (slot.get("requiredHeaders") or {}).items()}
        put_headers.setdefault("content-type", mime)
        put_headers.setdefault("content-length", str(size))

        # IMPORTANT: Never forward PDFPost Authorization or X-PDFPost-Source headers to R2.
        client, owns = self._build_client(timeout_seconds=timeout_seconds, follow_redirects=False)
        try:
            put_res = client.request(
                str(slot.get("method") or "PUT"),
                upload_url,
                content=data,
                headers=put_headers,
                follow_redirects=False,
            )
        except httpx.TimeoutException as exc:
            raise PdfPostTransportError("timeout", f"Timed out uploading temporary image: {exc}") from exc
        except httpx.RequestError as exc:
            raise PdfPostTransportError("network", f"Failed uploading temporary image: {exc}") from exc
        finally:
            if owns:
                client.close()

        if put_res.status_code < 200 or put_res.status_code >= 300:
            snippet = put_res.text[:500]
            raise PdfPostTransportError(
                "network",
                f"Temporary image PUT to object storage failed with HTTP {put_res.status_code}"
                + (f": {snippet}" if snippet else "."),
                UpstreamMeta(http_status=put_res.status_code),
            )

        return TempImageUploadResult(
            batch_id=str(payload.get("batchId") or ""),
            batch_token=str(payload.get("batchToken") or ""),
            key=str(slot["key"]),
            file_id=str(slot.get("fileId") or ""),
            client_ref=str(slot.get("clientRef") or safe_ref),
            content_type=mime,
            content_length=size,
            etag=put_res.headers.get("etag"),
            put_expires_in_secs=payload.get("putExpiresInSecs"),
            token_expires_in_secs=payload.get("tokenExpiresInSecs"),
        )

    def download_artifact(self, download_url: str, timeout_seconds: float | None = None) -> DownloadedArtifact:
        url = assert_safe_http_url(download_url, "artifact downloadUrl")
        # IMPORTANT: Never send PDFPost Authorization or X-PDFPost-Source headers to R2.
        client, owns = self._build_client(timeout_seconds=timeout_seconds, follow_redirects=True)
        try:
            response = client.get(url, follow_redirects=True)
        except httpx.TimeoutException as exc:
            raise PdfPostTransportError("timeout", f"Timed out downloading artifact: {exc}") from exc
        except httpx.RequestError as exc:
            raise PdfPostTransportError("network", f"Failed downloading artifact: {exc}") from exc
        finally:
            if owns:
                client.close()

        if response.status_code < 200 or response.status_code >= 300:
            raise PdfPostTransportError(
                "network",
                f"Artifact download failed with HTTP {response.status_code}.",
                UpstreamMeta(http_status=response.status_code),
            )
        if not response.content:
            raise PdfPostTransportError("invalid_response", "Downloaded artifact body is empty.")
        raw_ct = (response.headers.get("content-type") or "application/zip").split(";")[0].strip()
        return DownloadedArtifact(
            bytes=response.content,
            content_type=raw_ct or "application/zip",
            filename=parse_content_disposition_filename(response.headers.get("content-disposition")),
        )
