from __future__ import annotations

from typing import Any

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from client import PdfPostApiClient, PdfPostApiError, PdfPostTransportError


class PdfPostProvider(ToolProvider):
    def _build_client(self, credentials: dict[str, Any]) -> PdfPostApiClient:
        api_key = str(credentials.get("api_key") or "")
        base_url = str(credentials.get("base_url") or "") or None
        return PdfPostApiClient(api_key=api_key, base_url=base_url)

    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
        try:
            client = self._build_client(credentials)
            client.request_json("GET", "/workspace")
        except (ValueError, PdfPostApiError, PdfPostTransportError) as exc:
            raise ToolProviderCredentialValidationError(str(exc)) from exc
