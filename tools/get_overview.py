from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class GetOverviewTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        res = client.request_json(
            "GET",
            "/overview",
            query={
                "range": self._opt_str(params, "range") or "7d",
                "tz": self._opt_str(params, "tz") or "UTC",
            },
        )
        yield self.create_json_message(res.data if isinstance(res.data, dict) else {"result": res.data})
