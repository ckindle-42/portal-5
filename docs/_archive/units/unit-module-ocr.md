---
id: unit-module-ocr
kind: mixed
title: "OCR Module — Scanned PDF extraction for Open WebUI uploads"
sources:
- type: code
  path: portal/modules/ocr/tools/ocr_mcp.py
- type: code
  path: Dockerfile.mcp.ocr
- type: config
  path: config/portal.yaml
claims: []
confidence: high
tags:
- documents
- module
- ocr
---

# OCR Module — Scanned PDF extraction for Open WebUI uploads

## Tools

`portal.modules.ocr.tools.ocr_mcp` — the opt-in OCR MCP server, registered in
`config/portal.yaml` `mcp_fleet:` as `ocr`, port 8940. It accepts an Open WebUI
upload ID, reads only from the shared uploads directory, extracts existing text
layers, and applies Tesseract to pages without readable text. Its one tool,
`ocr_pdf`, joins the `auto-documents` workspace tool list, so a scanned upload
reaches the same document builder that reads ordinary PDFs.

## Module State

The switch is `modules.ocr.enabled` in `config/portal.yaml`; `portal module
enable ocr` and `portal module disable ocr` write it and start or stop the
`mcp-ocr` compose service. The Open WebUI MCP connection carries its own enable
flag in `imports/openwebui/mcp-servers.json`, so a user reaches the tool only
after both are turned on. This unit documents the switches; it does not hold
their live state.

For live enablement state, query `unit-fact-module-states` or run `portal module list`.

## Why

Scanned pages can have no searchable text layer even when ordinary PDF readers
display them, so the documents reader succeeds while returning nothing. Adding
recognition in place would drag Tesseract, its language data and its runtime
into the shared MCP image that every other tool server pulls. Keeping the
engine in its own service means the capability can be switched on where a user
needs it, bounded per page and per call, without changing the image anyone else
runs.
