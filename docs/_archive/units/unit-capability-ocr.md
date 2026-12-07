---
id: unit-capability-ocr
kind: mixed
title: "OCR MCP — scanned PDF text extraction"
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
- capability
- documents
- mcp
- ocr
---

# OCR MCP — scanned PDF text extraction

## What

The `portal-ocr` MCP service (`portal/modules/ocr/tools/ocr_mcp.py`, port 8940)
turns a scanned PDF into text. It exposes one tool, `ocr_pdf`, which resolves an
Open WebUI attachment ID beneath the shared uploads directory, keeps the text
layer a page already carries, and runs Tesseract only over the pages where that
layer is missing or too thin to read.

## How it's used

The tool takes the attachment file ID and a page cap, walks the PDF page by
page, and returns the extracted text to the calling model in one response.
Only uploads are accepted, so it cannot be pointed at an arbitrary host path.
Per-page output, total output and OCR time are each bounded, and the reply
distinguishes pages answered from the existing layer from pages actually
recognised.

## Why it exists

The documents reader returns a PDF's text layer, and a scanned or photographed
page has none — the read succeeds and comes back empty, so the assistant tells
the user it cannot read a file they can plainly see. Tesseract is a heavy
native dependency with language data and a runtime cost profile of its own, so
it does not belong in the shared documents image or the pipeline. A separate
service keeps the engine, the language packs and the bounded extraction in one
place, and lets an operator leave the whole capability out of the stack.

## Value

A user uploads a scanned contract or a photographed report, asks what it says,
and gets an answer drawn from the page content instead of a refusal. Pages that
already carry text skip recognition, so a mostly-digital PDF stays fast, and
the tool takes the same attachment ID the documents reader already receives —
no second upload, no separate workflow.
