# PDFPost Dify Plugin

Official Dify tool plugin for integrating [PDFPost](https://pdfpost.app) Open API (`/api/v1/*`) into **Dify** Workflows, Chatflows, and Agents.

## Scope & Attribution

- **15 tools (P0 + P1 + P2)** covering execution, async job polling, dry-run validation, temporary image uploads, template discovery, audit logs, workspace quota, and usage overview.
- **No `templates:write` draft-authoring endpoints**: template authoring stays in the PDFPost console and [`@pdfpost/mcp`](https://mcp.pdfpost.app/api/mcp) (which Dify can also connect to directly as a remote MCP server).
- **Source attribution**: every PDFPost Open API request sends `X-PDFPost-Source: agent` and `User-Agent: PDFPost-Agent/dify-plugin-pdfpost/0.1.0`.
- **Safe presigned R2 transfers**: `Authorization` and `X-PDFPost-Source` headers are never sent to Cloudflare R2 presigned upload/download URLs.
- **No automatic retries on billed mutations**: use optional `idempotency_key` (`Idempotency-Key` header, 24h replay).

## Tools (15)

| Tool | Open API Endpoint | Required Scope / Plan |
| :--- | :--- | :--- |
| `render_pdf` | `POST /api/v1/render` | `render` (`stream` PDF blob or `artifact` R2 URL) |
| `render_pdf_batch` | `POST /api/v1/render/batch` | `render` (supports `wait_for_completion` + `download_zip`) |
| `validate_render` | `POST /api/v1/validate` | `render` or `templates:read` (zero quota) |
| `upload_temp_image` | `POST /api/v1/render/batch-token` + R2 PUT | `render` (static `image/webp` or `image/svg+xml`, ≤ 5 MiB) |
| `deliver_email` | `POST /api/v1/deliver` | `email` + Pro+ (supports `wait_for_completion`) |
| `deliver_email_batch` | `POST /api/v1/deliver/batch` | `email` + Pro+ (supports `wait_for_completion`) |
| `get_job` | `GET /api/v1/jobs/{jobId}` | `render` or `email` by job type (optional `download_artifact`) |
| `list_pdf_templates` | `GET /api/v1/templates` | `templates:read` |
| `get_pdf_template` | `GET /api/v1/templates/{templateId}` | `templates:read` |
| `get_pdf_template_logs` | `GET /api/v1/templates/{templateId}/logs` | `logs:read` |
| `list_email_templates` | `GET /api/v1/email-templates` | `templates:read` + Pro+ |
| `get_email_template` | `GET /api/v1/email-templates/{emailTemplateId}` | `templates:read` + Pro+ |
| `get_email_template_logs` | `GET /api/v1/email-templates/{emailTemplateId}/logs` | `logs:read` + Pro+ |
| `get_workspace` | `GET /api/v1/workspace` | `workspace:read` (also used for credential validation) |
| `get_overview` | `GET /api/v1/overview` | `workspace:overview` |

## Credentials

- `api_key`: PDFPost API key (`ppk_...`, 47 chars)
- `base_url`: optional, defaults to `https://api.pdfpost.app/api/v1`

## Development & Testing

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt pyyaml pytest
.venv/bin/pytest -v
```

To package with Dify CLI:

```bash
dify plugin package .
```

## License

MIT
