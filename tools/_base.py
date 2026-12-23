from __future__ import annotations

import base64
import json
from collections.abc import Generator
from typing import Any

from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage

from client import JobPollTimeoutError, PdfPostApiClient, PdfPostApiError, PdfPostTransportError


def _compact(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None}


class PdfPostBaseTool(Tool):
    def _build_client(self) -> PdfPostApiClient:
        creds = self.runtime.credentials or {}
        api_key = str(creds.get("api_key") or "")
        base_url = str(creds.get("base_url") or "") or None
        return PdfPostApiClient(api_key=api_key, base_url=base_url)

    def _opt_str(self, params: dict[str, Any], key: str) -> str | None:
        raw = params.get(key)
        if raw is None:
            return None
        val = str(raw).strip()
        return val or None

    def _req_str(self, params: dict[str, Any], key: str) -> str:
        val = self._opt_str(params, key)
        if not val:
            raise ValueError(f"Parameter '{key}' is required.")
        return val

    def _opt_bool(self, params: dict[str, Any], key: str, default: bool = False) -> bool:
        raw = params.get(key)
        if raw is None or raw == "":
            return default
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            return raw.strip().lower() in ("true", "1", "yes", "on")
        return bool(raw)

    def _opt_int(self, params: dict[str, Any], key: str, default: int | None = None) -> int | None:
        raw = params.get(key)
        if raw is None or raw == "":
            return default
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Parameter '{key}' must be an integer.") from exc

    def _opt_float(self, params: dict[str, Any], key: str, default: float) -> float:
        raw = params.get(key)
        if raw is None or raw == "":
            return default
        try:
            return float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Parameter '{key}' must be a number.") from exc

    def _parse_json_value(self, raw: Any, key: str) -> Any:
        if raw is None or raw == "":
            return None
        if isinstance(raw, (dict, list)):
            return raw
        if isinstance(raw, str):
            stripped = raw.strip()
            if not stripped:
                return None
            try:
                return json.loads(stripped)
            except ValueError as exc:
                raise ValueError(f"Parameter '{key}' must be valid JSON: {exc}") from exc
        raise ValueError(f"Parameter '{key}' must be a JSON string, object, or array.")

    def _parse_json_object(self, params: dict[str, Any], key: str, *, required: bool = False) -> dict[str, Any]:
        parsed = self._parse_json_value(params.get(key), key)
        if parsed is None:
            if required:
                raise ValueError(f"Parameter '{key}' is required and must be a JSON object.")
            return {}
        if not isinstance(parsed, dict):
            raise ValueError(f"Parameter '{key}' must be a JSON object.")
        return parsed

    def _parse_json_array(
        self,
        params: dict[str, Any],
        key: str,
        *,
        required: bool = False,
        allow_empty: bool = False,
    ) -> list[Any] | None:
        parsed = self._parse_json_value(params.get(key), key)
        if parsed is None:
            if required:
                raise ValueError(f"Parameter '{key}' is required and must be a JSON array.")
            return None
        if not isinstance(parsed, list):
            raise ValueError(f"Parameter '{key}' must be a JSON array.")
        if not allow_empty and len(parsed) == 0:
            raise ValueError(f"Parameter '{key}' must be a non-empty JSON array.")
        return parsed

    def _parse_cc(self, raw: Any) -> list[str] | None:
        if raw is None or raw == "":
            return None
        if isinstance(raw, list):
            items = [str(item).strip() for item in raw if str(item).strip()]
            return items or None
        text = str(raw).strip()
        if not text:
            return None
        if text.startswith("["):
            parsed = self._parse_json_value(text, "cc")
            if isinstance(parsed, list):
                items = [str(item).strip() for item in parsed if str(item).strip()]
                return items or None
        items = [part.strip() for part in text.split(",") if part.strip()]
        return items or None

    def _extract_image_input(self, params: dict[str, Any]) -> tuple[bytes, str, str]:
        file_obj = params.get("image_file")
        override_mime = self._opt_str(params, "content_type")
        client_ref = self._opt_str(params, "client_ref")

        if file_obj is not None:
            mime = override_mime or str(getattr(file_obj, "mime_type", "") or "").strip()
            filename = client_ref or str(getattr(file_obj, "filename", "") or "upload").strip()
            raw_bytes = getattr(file_obj, "blob", None)
            if not isinstance(raw_bytes, (bytes, bytearray)):
                raise ValueError("Uploaded image_file does not expose binary bytes.")
            return bytes(raw_bytes), mime, filename or "upload"

        b64 = self._opt_str(params, "image_base64")
        if b64:
            if "," in b64 and b64.lower().startswith("data:"):
                header, b64 = b64.split(",", 1)
                if not override_mime and ";" in header:
                    override_mime = header[5:].split(";", 1)[0].strip()
            try:
                raw_bytes = base64.b64decode(b64, validate=True)
            except Exception as exc:
                raise ValueError(f"Parameter 'image_base64' is not valid base64: {exc}") from exc
            return raw_bytes, override_mime or "image/webp", client_ref or "upload"

        raise ValueError("Either 'image_file' or 'image_base64' is required.")

    def _yield_job_with_optional_zip(
        self,
        client: PdfPostApiClient,
        job: dict[str, Any],
        *,
        download_zip: bool,
    ) -> Generator[ToolInvokeMessage, None, None]:
        yield self.create_json_message(job)
        if not download_zip:
            return
        download_url = str(job.get("downloadUrl") or "").strip()
        if not download_url or job.get("artifactExpired") is True:
            return
        artifact = client.download_artifact(download_url)
        filename = str(job.get("downloadFilename") or artifact.filename or f"pdfpost-{job.get('jobId', 'batch')}.zip")
        yield self.create_blob_message(
            blob=artifact.bytes,
            meta={
                "mime_type": artifact.content_type or "application/zip",
                "filename": filename,
            },
        )

    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        try:
            yield from self._run(tool_parameters)
        except (PdfPostApiError, PdfPostTransportError, JobPollTimeoutError) as exc:
            raise RuntimeError(str(exc)) from exc

    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        raise NotImplementedError
