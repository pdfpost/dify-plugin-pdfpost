from __future__ import annotations

from collections.abc import Generator
from typing import Any
from urllib.parse import quote

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool


class GetJobTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        job_id = self._req_str(params, "job_id")
        res = client.request_json("GET", f"/jobs/{quote(job_id, safe='')}")
        job = res.data if isinstance(res.data, dict) else {"jobId": job_id, "result": res.data}
        yield from self._yield_job_with_optional_zip(
            client,
            job,
            download_zip=self._opt_bool(params, "download_artifact", False),
        )
