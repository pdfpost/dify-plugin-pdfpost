from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from client import wait_for_job
from tools._base import PdfPostBaseTool, _compact


class RenderPdfBatchTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        template_id = self._req_str(params, "template_id")
        data = self._parse_json_array(params, "data", required=True, allow_empty=False)
        body = _compact(
            {
                "templateId": template_id,
                "versionId": self._opt_str(params, "version_id"),
                "batchToken": self._opt_str(params, "batch_token"),
                "data": data,
                "filename": self._opt_str(params, "filename"),
                "filenameRule": self._opt_str(params, "filename_rule"),
            }
        )
        res = client.request_json(
            "POST",
            "/render/batch",
            json_body=body,
            idempotency_key=self._opt_str(params, "idempotency_key"),
        )
        submitted = res.data if isinstance(res.data, dict) else {"result": res.data}
        if not self._opt_bool(params, "wait_for_completion", False):
            yield self.create_json_message(submitted)
            return

        job_id = str(submitted.get("jobId") or "")
        if not job_id:
            yield self.create_json_message(submitted)
            return

        job = wait_for_job(
            client,
            job_id,
            poll_interval_seconds=self._opt_float(params, "poll_interval_seconds", 2.0),
            poll_timeout_seconds=self._opt_float(params, "poll_timeout_seconds", 120.0),
        )
        yield from self._yield_job_with_optional_zip(
            client,
            job,
            download_zip=self._opt_bool(params, "download_zip", False),
        )
