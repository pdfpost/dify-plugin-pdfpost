from __future__ import annotations

from collections.abc import Generator
from typing import Any
from urllib.parse import quote

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class GetEmailTemplateTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        email_template_id = self._req_str(params, "email_template_id")
        res = client.request_json(
            "GET",
            f"/email-templates/{quote(email_template_id, safe='')}",
            query={"versionId": self._opt_str(params, "version_id")},
        )
        yield self.create_json_message(res.data if isinstance(res.data, dict) else {"result": res.data})
