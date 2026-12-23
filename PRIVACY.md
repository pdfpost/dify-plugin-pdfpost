# PDFPost Dify Plugin — Privacy Policy

Last updated: 2026-12-23

The **PDFPost** Dify plugin acts as a thin, stateless adapter between your Dify workspace and the PDFPost Open API (`https://api.pdfpost.app/api/v1` by default, or your configured self-hosted base URL).

## Data Sent to PDFPost

- **Authentication**: Your PDFPost API key (`ppk_...`) is sent in memory as `Authorization: Bearer <api_key>` solely to PDFPost API endpoints. It is never persisted, logged, or echoed in error messages.
- **Request Attribution**: Requests to PDFPost include `X-PDFPost-Source: agent` and `User-Agent: PDFPost-Agent/dify-plugin-pdfpost/0.1.0`.
- **Operation Payloads**: Render data, email recipient addresses/metadata, template queries, and optional temporary WebP/SVG images are forwarded only to perform the tool action you invoked.
- **Object Storage Transfers**: Presigned Cloudflare R2 upload/download URLs receive only the image or artifact bytes—your PDFPost API key and source headers are **never** sent to R2 URLs.

## Data Retention

This plugin does not store credentials, templates, rendered PDFs, or email payloads. Retention and security on the PDFPost platform follow the [PDFPost Privacy Policy](https://pdfpost.app/privacy).
