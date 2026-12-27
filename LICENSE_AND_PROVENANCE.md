# License and Provenance Statement

## Task Identification

| Field | Value |
| --- | --- |
| Task ID | `pay_escrow_split_pipe_17348` |
| Track / Category | `B4-payment-clearing-pipeline-refactoring` |
| Repository | `pay_escrow_split_pipe_17348` |
| Delivery Date (UTC) | `2026-12-27` |
| Contributor | `PebbleWorks` |

## Originality and Provenance

All task specifications, starting workspace scaffolds, reference solutions, alternative implementations, verifiers, milestone graphs, synthetic datasets, and audit scripts in this repository were authored clean-room by the contributor specifically for this task delivery.

This delivery was not created by stripping implementations from an existing third-party repository or re-packaging confidential employer, client, or proprietary source code. All sample records, merchant identifiers, order events, refund events, logs, and fixture data are 100% synthetic (deterministic `seed=417348`) and generated solely for offline testing and evaluation.

## License Grant and AI Training / Evaluation Rights

All original materials in this repository are licensed under the MIT License (full text below and in `LICENSE`).

In addition to the permissions in the MIT License, the contributor grants the commissioning party, the platform, and their designated licensees a perpetual, irrevocable, worldwide, non-exclusive, royalty-free, transferable, and sublicensable license to use, copy, store, distribute, publicly display, modify, adapt, translate, reformat, and create derivative works from all original materials in this repository for:

- Training, pre-training, post-training, fine-tuning, reinforcement learning, and distillation of artificial intelligence and machine learning models.
- Automated and human benchmark evaluation, scoring, calibration, and safety or anti-cheat auditing.
- Redaction, re-packaging, synthetic augmentation, and incorporation into internal or commercial benchmark datasets.

## Data Hygiene and Compliance Attestation

Before delivery, the repository was scanned with automated license, secret, and PII checks. The contributor attests that this repository contains:

- No real production data, merchant accounts, buyer records, or internal corporate logs.
- No live credentials, API tokens, cloud access keys, GitHub personal access tokens, or private cryptographic keys.
- No real personal identifying information (including real phone numbers, national ID numbers, physical addresses, or private emails).
- No unauthorized third-party proprietary code, paid assets without redistribution rights, or restrictive share-alike dependencies.

## Third-Party Dependencies and Assets

All external packages and container base images used in this repository carry permissive open-source licenses and are documented below. See `audit/spdx_inventory.json` for the machine-readable SPDX inventory.

| Component | Version | Ecosystem | SPDX License | Source URL | Usage Scope |
| --- | --- | --- | --- | --- | --- |
| `fastapi` | `0.115.6` | `python` | `MIT` | `https://pypi.org/project/fastapi/0.115.6/` | Offline HTTP API runtime |
| `uvicorn` | `0.32.1` | `python` | `BSD-3-Clause` | `https://pypi.org/project/uvicorn/0.32.1/` | Offline ASGI server |
| `pydantic` | `2.10.3` | `python` | `MIT` | `https://pypi.org/project/pydantic/2.10.3/` | Request/response models |
| `pg8000` | `1.31.2` | `python` | `BSD-3-Clause` | `https://pypi.org/project/pg8000/1.31.2/` | Pure-Python Postgres DB-API driver |
| `pyyaml` | `6.0.2` | `python` | `MIT` | `https://pypi.org/project/PyYAML/6.0.2/` | Task metadata parsing |
| `pytest` | `8.3.4` | `python` | `MIT` | `https://pypi.org/project/pytest/8.3.4/` | Offline test verification |
| `ruff` | `0.8.4` | `python` | `MIT` | `https://pypi.org/project/ruff/0.8.4/` | Static lint verification |
| `python:3.12-slim` | `3.12` | `container` | `PSF-2.0` | `https://hub.docker.com/_/python` | Runtime container base |
| `postgres:16-alpine` | `16` | `container` | `PostgreSQL` | `https://hub.docker.com/_/postgres` | Database container base |

## Verification Artifacts

- `audit/compliance_scan.txt`: automated license policy, secret regex, and PII scan summary.
- `audit/spdx_inventory.json`: structured SPDX dependency inventory across detected ecosystems.
- `audit/SHA256SUMS`: deterministic SHA-256 integrity manifest covering repository files.
- `milestones/DAG.json` and `milestones/trace.jsonl`: milestone dependency graph and execution telemetry.

## MIT License

Copyright (c) 2026 PebbleWorks

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
