---
id: unit-model-catalog-nvidia-nemotron-3-5-lightning-30b-a3b-oq4e-mtp
kind: what
title: "MODEL_CATALOG \u2014 `NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp`"
sources:
- type: code
  path: config/backends.yaml
claims: []
confidence: high
tags:
- docs
- verified-v1
---

`NVIDIA-Nemotron-3.5-Lightning-30B-A3B-oQ4e-mtp` was the 4-bit MLX side-car checkpoint for NVIDIA's Nemotron 3.5 Lightning 30B-A3B MoE model (~3B active params/token), quantized via oMLX's oQ4e mixed-precision format with real `mtp.*` weight tensors for the `nemotron_h` architecture (the plain `mlx-community/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-4bit` conversion ships no MTP head). Added 2026-08-14; required oMLX 0.6.0.dev1's MTPLX side-car MTP import path. Registered in `config/backends.yaml`'s `omlx-general` entry (group `general`, `priority: 10`) with `supports_tools: true`, live-audited via a direct tool-call probe. Its oMLX-shadow alias (GGUF hint → checkpoint) was lost in the 2026-11-06 seat switch, when `auto-daily` and `auto-daily::nemotron` moved to hinting the Ollama GGUF `hf.co/bartowski/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF:Q4_K_M-ctx32k` tag directly; from then on no alias and no workspace hint reached the checkpoint, and the 2026-12-04 operator cleanup round deleted the `omlx-general` registration (20.3 GiB on disk; checkpoint deletion is the operator's round). With `mtp_enabled: true` it had measured 70.0-70.3 tok/s versus 52.9-53.1 tok/s on the Ollama GGUF baseline (~1.33x), with a 76-87% MTP draft-accept rate — the measurement that anchors the fleet's MTP intake rule. The Nemotron family itself stays in the fleet on the seated Ollama GGUF tag.

## Why

The decisive fact is the lost alias: a registered oMLX entry that no alias and no hint reaches is dead weight (20.3 GiB), and the seat it once shadowed had moved on two months earlier. The measured MTP numbers are kept as the provenance of the MTP intake rule (`scripts/validation/inference.py`), which generalises this checkpoint's profile.
