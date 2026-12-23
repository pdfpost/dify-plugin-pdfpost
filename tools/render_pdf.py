from __future__ import annotations

from collections.abc import Generator
from typing import Any

from dify_plugin.entities.tool import ToolInvokeMessage

from tools._base import PdfPostBaseTool, _compact


class RenderPdfTool(PdfPostBaseTool):
    def _run(self, params: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        client = self._build_client()
        template_id = self._req_str(params, "template_id")
        data = self._parse_json_object(params, "data", required=True)
        output = (self._opt_str(params, "output") or "stream").lower()
        if output not in ("stream", "artifact"):
            raise ValueError("Parameter 'output' must be 'stream' or 'artifact'.")

        body = _compact(
            {
                "templateId": template_id,
                "versionId": self._opt_str(params, "version_id"),
                "batchToken": self._opt_str(params, "batch_token"),
                "data": data,
                "filename": self._opt_str(params, "filename"),
                "output": output,
            }
        )
        idempotency_key = self._opt_str(params, "idempotency_key")

        if output == "artifact":
            res = client.request_json("POST", "/render", json_body=body, idempotency_key=idempotency_key)
            payload = res.data if isinstance(res.data, dict) else {"result": res.data}
            yield self.create_json_message(payload)
            if isinstance(payload, dict) and payload.get("downloadUrl"):
                yield self.create_text_message(str(payload["downloadUrl"]))
            return

        pdf = client.request_pdf("/render", json_body=body, idempotency_key=idempotency_key)
        filename = pdf.filename or self._opt_str(params, "filename") or f"{template_id}.pdf"
        if not filename.lower().endswith(".pdf"):
            filename = f"{filename}.pdf"

        meta_json = _compact(
            {
                "requestId": pdf.meta.request_id,
                "templateId": template_id,
                "templateVersionId": pdf.template_version_id,
                "filename": filename,
                "pageCount": pdf.page_count,
                "renderMs": pdf.render_ms,
                "pdfBytes": pdf.pdf_bytes if pdf.pdf_bytes is not None else len(pdf.bytes),
                "billedPdf": pdf.billed_pdf,
                "idempotentReplay": pdf.idempotent_replay,
                "output": "stream",
            }
        )
        yield self.create_blob_message(
            blob=pdf.bytes,
            meta={
                "mime_type": "application/pdf",
                "filename": filename,
            },
        )
        yield self.create_json_message(meta_json)
