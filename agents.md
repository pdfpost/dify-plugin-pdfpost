# dify-plugin-pdfpost

Independent Git repository providing the Python Dify tool plugin (`dify-plugin` SDK) for PDFPost Open API (`/api/v1/*`).

## Conventions

- **15 tools (P0 + P1 + P2)**; intentionally omits `templates:write` draft-authoring endpoints (use PDFPost console or `pdfpost-mcp` for authoring).
- Always send `X-PDFPost-Source: agent` and `User-Agent: PDFPost-Agent/dify-plugin-pdfpost/0.1.0` to PDFPost API endpoints.
- Never send `Authorization` or `X-PDFPost-Source` headers to Cloudflare R2 presigned URLs (`upload_temp_image` PUT, `download_artifact` GET).
- Never auto-retry billed mutations (`POST /render`, `POST /render/batch`, `POST /deliver`, `POST /deliver/batch`); pass `Idempotency-Key` when provided.
- Email delivery separates variables: `POST /deliver` uses email-only `data` + slot-ordered `attachments: [{ pdfTemplateId, data }]` (`data: {}` skips a slot and its PDF quota); `POST /deliver/batch` puts `attachments` inside each `recipients[]` entry with no top-level `attachments`.
- Async `wait_for_completion` polling uses 1.25x backoff (capped at 10s), honors HTTP `429 Retry-After`, and raises `JobPollTimeoutError` carrying `job_id` + `last_job`.
- All YAML manifests and tool configs validate against `dify_plugin` Pydantic models in `tests/test_manifest_and_yamls.py`.

## Layout

- `manifest.yaml`, `main.py`, `PRIVACY.md`, `_assets/icon.svg` — Plugin entrypoint and metadata.
- `provider/pdfpost.yaml`, `provider/pdfpost.py` — Credentials & `GET /workspace` validation.
- `client/api_client.py`, `client/polling.py` — HTTP client, error hints, 2-step temp image upload, artifact download, async polling.
- `tools/_base.py` — Shared tool base class (`PdfPostBaseTool`).
- `tools/*.yaml`, `tools/*.py` — 15 bilingual (`en_US` + `zh_Hans`) Dify tools.
- `tests/` — Pytest suite (schema validation, HTTP mock transport, polling, all 15 tools).

## Commands

```bash
.venv/bin/pytest -v
```
