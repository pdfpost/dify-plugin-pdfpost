from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from client import wait_for_job
from tools._base import PdfPostBaseTool, _compact


class DeliverEmailBatchTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        email_template_id = self._req_str(params, "email_template_id")
        recipients = self._parse_json_array(params, "recipients", required=True, allow_empty=False)
        attachments = self._parse_json_array(params, "attachments", required=False, allow_empty=True)

        body = _compact(
            {
                "emailTemplateId": email_template_id,
                "versionId": self._opt_str(params, "version_id"),
                "recipients": recipients,
                "attachments": attachments,
                "channelId": self._opt_str(params, "channel_id"),
                "routingRuleId": self._opt_str(params, "routing_rule_id"),
            }
        )
        res = client.request_json(
            "POST",
            "/deliver/batch",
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
        yield self.create_json_message(job)
