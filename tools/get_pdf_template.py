from __future__ import annotations

from collections.abc import Generator
from typing import Any
from urllib.parse import quote

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class GetPdfTemplateTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        template_id = self._req_str(params, "template_id")
        res = client.request_json("GET", f"/templates/{quote(template_id, safe='')}")
        yield self.create_json_message(res.data if isinstance(res.data, dict) else {"result": res.data})
