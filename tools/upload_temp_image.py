from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class UploadTempImageTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        raw_bytes, mime_type, client_ref = self._extract_image_input(params)
        uploaded = client.upload_temp_image(
            data=raw_bytes,
            content_type=mime_type,
            client_ref=client_ref,
            existing_batch_token=self._opt_str(params, "existing_batch_token"),
        )
        yield self.create_json_message(uploaded.to_dict())
