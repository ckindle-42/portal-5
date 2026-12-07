---
id: unit-code-tests
kind: what
title: tests subsystem (656 files)
sources:
- type: code
  path: tests/__init__.py
  commit: 2d5a330838e1
- type: code
  path: tests/_netguard/netguard.py
  commit: 2d5a330838e1
- type: code
  path: tests/_netguard/sitecustomize.py
  commit: 2d5a330838e1
- type: code
  path: live/benchmarks/bench/__init__.py
  commit: 2d5a330838e1
- type: code
  path: live/benchmarks/bench/adhoc_probe.py
  commit: 2d5a330838e1
claims:
- probe: repo.path.exists
  path: tests/__init__.py
  equals: true
confidence: high
tags:
- code
- tests
---

# tests subsystem

**Files:** 656

- `tests/__init__.py`
- `tests/_netguard/netguard.py`
- `tests/_netguard/sitecustomize.py`
- `live/benchmarks/bench/__init__.py`
- `live/benchmarks/bench/adhoc_probe.py`
- `live/benchmarks/bench/cli.py`
- `live/benchmarks/bench/config.py`
- `live/benchmarks/bench/discovery.py`
- `live/benchmarks/bench/lifecycle.py`
- `live/benchmarks/bench/measure.py`
- `live/benchmarks/bench/notify.py`
- `live/benchmarks/bench/prompts.py`
- `live/benchmarks/bench/report.py`
- `live/benchmarks/bench/results_io.py`
- `live/benchmarks/bench/runners.py`
- `live/benchmarks/bench_cad_gauntlet_v2.py`
- `live/benchmarks/bench_cad_probe.py`
- `live/benchmarks/bench_candidates_v10.py`
- `live/benchmarks/bench_capability.py`
- `live/benchmarks/bench_compliance_probe.py`
- ... and 636 more
