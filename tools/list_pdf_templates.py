from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class ListPdfTemplatesTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        res = client.request_json(
            "GET",
            "/templates",
            query={
                "q": self._opt_str(params, "q"),
                "category": self._opt_str(params, "category"),
                "status": self._opt_str(params, "status"),
                "cursor": self._opt_str(params, "cursor"),
                "limit": self._opt_int(params, "limit"),
            },
        )
        yield self.create_json_message(res.data if isinstance(res.data, dict) else {"items": res.data})
