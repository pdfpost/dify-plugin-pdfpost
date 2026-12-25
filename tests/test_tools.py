import base64
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

from client import PdfPostApiClient
from provider.pdfpost import PdfPostProvider
from tools.deliver_email import DeliverEmailTool
from tools.deliver_email_batch import DeliverEmailBatchTool
from tools.get_email_template import GetEmailTemplateTool
from tools.get_email_template_logs import GetEmailTemplateLogsTool
from tools.get_job import GetJobTool
from tools.get_overview import GetOverviewTool
from tools.get_pdf_template import GetPdfTemplateTool
from tools.get_pdf_template_logs import GetPdfTemplateLogsTool
from tools.get_workspace import GetWorkspaceTool
from tools.list_email_templates import ListEmailTemplatesTool
from tools.list_pdf_templates import ListPdfTemplatesTool
from tools.render_pdf import RenderPdfTool
from tools.render_pdf_batch import RenderPdfBatchTool
from tools.upload_temp_image import UploadTempImageTool
from tools.validate_render import ValidateRenderTool

VALID_KEY = "ppk_" + ("C" * 43)


def _mock_transport(state: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        state["requests"].append(request)

        if path == "/r2-put":
            return httpx.Response(200, headers={"etag": '"etag-mock"'})
        if path == "/r2-zip":
            return httpx.Response(
                200,
                content=b"PK\x03\x04zip",
                headers={"content-type": "application/zip", "content-disposition": 'attachment; filename="batch.zip"'},
            )
        if path == "/api/v1/workspace":
            return httpx.Response(200, json={"workspace": {"id": "ws1", "planCode": "pro"}})
        if path == "/api/v1/overview":
            return httpx.Response(200, json={"range": "7d", "tz": request.url.params.get("tz", "UTC")})
        if path == "/api/v1/templates":
            return httpx.Response(200, json={"items": [{"templateId": "T1"}]})
        if path == "/api/v1/templates/T1":
            return httpx.Response(200, json={"templateId": "T1", "inputSchema": {}})
        if path == "/api/v1/templates/T1/logs":
            return httpx.Response(200, json={"templateId": "T1", "items": [{"id": "l1"}]})
        if path == "/api/v1/email-templates":
            return httpx.Response(200, json={"items": [{"emailTemplateId": "E1"}]})
        if path == "/api/v1/email-templates/E1":
            return httpx.Response(200, json={"emailTemplateId": "E1", "routing": None})
        if path == "/api/v1/email-templates/E1/logs":
            return httpx.Response(200, json={"emailTemplateId": "E1", "items": [{"id": "el1"}]})
        if path == "/api/v1/validate":
            return httpx.Response(200, json={"valid": True, "errors": []})
        if path == "/api/v1/render/batch-token":
            return httpx.Response(
                200,
                json={
                    "batchId": "b1",
                    "batchToken": "tok1",
                    "slots": [
                        {
                            "clientRef": "logo.webp",
                            "fileId": "f1",
                            "key": "tmp:b1/f1.webp",
                            "uploadUrl": "https://r2.example.com/r2-put",
                            "method": "PUT",
                            "requiredHeaders": {"content-type": "image/webp", "content-length": "4"},
                        }
                    ],
                },
            )
        if path == "/api/v1/render":
            body = json.loads(request.content.decode())
            if body.get("output") == "artifact":
                return httpx.Response(
                    200,
                    json={
                        "requestId": "req-art",
                        "downloadFilename": "CI.pdf",
                        "downloadUrl": "https://r2.example.com/r2-zip",
                    },
                )
            return httpx.Response(
                200,
                content=b"%PDF-mock",
                headers={
                    "content-type": "application/pdf",
                    "content-disposition": 'attachment; filename="CI.pdf"',
                    "x-page-count": "1",
                    "x-billed-pdf": "1",
                },
            )
        if path == "/api/v1/render/batch":
            return httpx.Response(202, json={"jobId": "JB1", "status": "queued"})
        if path == "/api/v1/deliver":
            return httpx.Response(202, json={"jobId": "JD1", "status": "queued"})
        if path == "/api/v1/deliver/batch":
            return httpx.Response(202, json={"jobId": "JDB1", "status": "queued"})
        if path == "/api/v1/jobs/JB1":
            state["jb_polls"] += 1
            if state["jb_polls"] == 1:
                return httpx.Response(200, json={"jobId": "JB1", "status": "processing"})
            return httpx.Response(
                200,
                json={
                    "jobId": "JB1",
                    "status": "succeeded",
                    "downloadFilename": "batch.zip",
                    "downloadUrl": "https://r2.example.com/r2-zip",
                    "artifactExpired": False,
                },
            )
        if path == "/api/v1/jobs/JD1":
            return httpx.Response(200, json={"jobId": "JD1", "status": "succeeded", "messageId": "re_1"})
        if path == "/api/v1/jobs/JDB1":
            return httpx.Response(200, json={"jobId": "JDB1", "status": "succeeded", "completed": 2})
        return httpx.Response(404, json={"error": "not_found", "message": path})

    return httpx.MockTransport(handler)


def _bind_tool(tool_cls, transport: httpx.MockTransport):
    tool = object.__new__(tool_cls)
    tool.response_type = ToolInvokeMessage
    tool.runtime = SimpleNamespace(credentials={"api_key": VALID_KEY, "base_url": "https://api.pdfpost.app"})
    tool._build_client = lambda: PdfPostApiClient(api_key=VALID_KEY, transport=transport)  # type: ignore[method-assign]
    return tool


def test_provider_validate_credentials() -> None:
    state: dict[str, Any] = {"requests": [], "jb_polls": 0}
    provider = object.__new__(PdfPostProvider)
    provider._build_client = lambda creds: PdfPostApiClient(  # type: ignore[method-assign]
        api_key=creds.get("api_key", ""),
        transport=_mock_transport(state),
    )
    provider._validate_credentials({"api_key": VALID_KEY})
    assert state["requests"][0].headers["x-pdfpost-source"] == "agent"

    with pytest.raises(ToolProviderCredentialValidationError):
        provider._validate_credentials({"api_key": "invalid"})


def test_all_15_tools_end_to_end() -> None:
    state: dict[str, Any] = {"requests": [], "jb_polls": 0}
    transport = _mock_transport(state)

    # 1. render_pdf (stream & artifact)
    msgs = list(_bind_tool(RenderPdfTool, transport)._invoke({"template_id": "T1", "data": '{"a":1}', "output": "stream"}))
    assert msgs[0].type == ToolInvokeMessage.MessageType.BLOB
    assert msgs[0].message.blob == b"%PDF-mock"
    assert msgs[0].meta == {"mime_type": "application/pdf", "filename": "CI.pdf"}
    assert msgs[1].type == ToolInvokeMessage.MessageType.JSON

    art_msgs = list(_bind_tool(RenderPdfTool, transport)._invoke({"template_id": "T1", "data": '{"a":1}', "output": "artifact"}))
    assert art_msgs[0].type == ToolInvokeMessage.MessageType.JSON
    assert art_msgs[0].message.json_object["downloadFilename"] == "CI.pdf"
    assert art_msgs[1].type == ToolInvokeMessage.MessageType.TEXT

    # 2. render_pdf_batch (wait + download_zip)
    rb_msgs = list(
        _bind_tool(RenderPdfBatchTool, transport)._invoke(
            {
                "template_id": "T1",
                "data": '[{"a":1}]',
                "wait_for_completion": True,
                "poll_interval_seconds": 0.05,
                "poll_timeout_seconds": 5,
                "download_zip": True,
            }
        )
    )
    assert rb_msgs[0].message.json_object["status"] == "succeeded"
    assert rb_msgs[1].type == ToolInvokeMessage.MessageType.BLOB
    assert rb_msgs[1].meta["mime_type"] == "application/zip"

    # 3. validate_render
    v_msgs = list(_bind_tool(ValidateRenderTool, transport)._invoke({"template_id": "T1", "data": '{"a":1}', "strict": True}))
    assert v_msgs[0].message.json_object["valid"] is True

    # 4. upload_temp_image (file object & base64)
    fake_file = SimpleNamespace(mime_type="image/webp", filename="logo.webp", blob=b"\x01\x02\x03\x04")
    up_msgs = list(_bind_tool(UploadTempImageTool, transport)._invoke({"image_file": fake_file}))
    assert up_msgs[0].message.json_object["key"] == "tmp:b1/f1.webp"

    b64 = base64.b64encode(b"\x01\x02\x03\x04").decode()
    up_b64_msgs = list(_bind_tool(UploadTempImageTool, transport)._invoke({"image_base64": f"data:image/webp;base64,{b64}", "client_ref": "logo.webp"}))
    assert up_b64_msgs[0].message.json_object["key"] == "tmp:b1/f1.webp"

    # 5. deliver_email (with wait_for_completion)
    de_msgs = list(
        _bind_tool(DeliverEmailTool, transport)._invoke(
            {
                "email_template_id": "E1",
                "to": "a@example.com",
                "cc": "b@example.com, c@example.com",
                "data": '{"customer":"Alice"}',
                "attachments": '[{"pdfTemplateId":"T1","data":{"invoiceNo":"CI-1"}}]',
                "wait_for_completion": True,
                "poll_interval_seconds": 0.05,
                "poll_timeout_seconds": 5,
            }
        )
    )
    assert de_msgs[0].message.json_object["messageId"] == "re_1"
    deliver_req = next(r for r in state["requests"] if r.url.path == "/api/v1/deliver")
    deliver_body = json.loads(deliver_req.content.decode())
    assert deliver_body["data"] == {"customer": "Alice"}
    assert deliver_body["attachments"] == [{"pdfTemplateId": "T1", "data": {"invoiceNo": "CI-1"}}]

    # 6. deliver_email_batch (with wait_for_completion)
    deb_msgs = list(
        _bind_tool(DeliverEmailBatchTool, transport)._invoke(
            {
                "email_template_id": "E1",
                "recipients": '[{"to":"x@example.com","data":{"customer":"X"},"attachments":[{"pdfTemplateId":"T1","data":{}}]}]',
                "wait_for_completion": True,
                "poll_interval_seconds": 0.05,
                "poll_timeout_seconds": 5,
            }
        )
    )
    assert deb_msgs[0].message.json_object["completed"] == 2
    batch_req = next(r for r in state["requests"] if r.url.path == "/api/v1/deliver/batch")
    batch_body = json.loads(batch_req.content.decode())
    assert "attachments" not in batch_body
    assert batch_body["recipients"][0]["attachments"] == [{"pdfTemplateId": "T1", "data": {}}]

    # 7. get_job (with download_artifact)
    j_msgs = list(_bind_tool(GetJobTool, transport)._invoke({"job_id": "JB1", "download_artifact": True}))
    assert j_msgs[0].message.json_object["status"] == "succeeded"
    assert j_msgs[1].type == ToolInvokeMessage.MessageType.BLOB

    # 8-15. template discovery, logs, workspace, overview
    assert list(_bind_tool(ListPdfTemplatesTool, transport)._invoke({}))[0].message.json_object["items"][0]["templateId"] == "T1"
    assert list(_bind_tool(GetPdfTemplateTool, transport)._invoke({"template_id": "T1"}))[0].message.json_object["templateId"] == "T1"
    assert list(_bind_tool(GetPdfTemplateLogsTool, transport)._invoke({"template_id": "T1"}))[0].message.json_object["items"][0]["id"] == "l1"
    assert list(_bind_tool(ListEmailTemplatesTool, transport)._invoke({}))[0].message.json_object["items"][0]["emailTemplateId"] == "E1"
    assert list(_bind_tool(GetEmailTemplateTool, transport)._invoke({"email_template_id": "E1"}))[0].message.json_object["emailTemplateId"] == "E1"
    assert list(_bind_tool(GetEmailTemplateLogsTool, transport)._invoke({"email_template_id": "E1"}))[0].message.json_object["items"][0]["id"] == "el1"
    assert list(_bind_tool(GetWorkspaceTool, transport)._invoke({}))[0].message.json_object["workspace"]["id"] == "ws1"
    assert list(_bind_tool(GetOverviewTool, transport)._invoke({"range": "7d", "tz": "Asia/Shanghai"}))[0].message.json_object["tz"] == "Asia/Shanghai"
