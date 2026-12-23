from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool, _compact


class ValidateRenderTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        template_id = self._req_str(params, "template_id")
        data = self._parse_json_value(params.get("data"), "data")
        if not isinstance(data, (dict, list)):
            raise ValueError("Parameter 'data' must be a JSON object or non-empty array.")
        if isinstance(data, list) and len(data) == 0:
            raise ValueError("Parameter 'data' array must not be empty.")

        body = _compact(
            {
                "templateId": template_id,
                "versionId": self._opt_str(params, "version_id"),
                "batchToken": self._opt_str(params, "batch_token"),
                "data": data,
                "strict": self._opt_bool(params, "strict", False),
            }
        )
        res = client.request_json("POST", "/validate", json_body=body)
        yield self.create_json_message(res.data if isinstance(res.data, dict) else {"result": res.data})
