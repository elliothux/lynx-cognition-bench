# Third-Party Software & Data Licenses

This document records the licensing and attribution boundaries for all upstream datasets, runtime environments, base models, and training/inference frameworks used in **Lynx Cognition Bench (`v1`)**, corresponding to Appendix A of [TECHNICAL-REPORT.md](docs/TECHNICAL-REPORT.md) and [TECHNICAL-REPORT.zh-CN.md](docs/TECHNICAL-REPORT.zh-CN.md).

First-party benchmark code, harness scripts, manifests, and documentation authored by the Lynx Cognition team are licensed under the **MIT License** (see [LICENSE](LICENSE)).

## Component License Matrix

| Component | Version / Pinned Ref | License | Usage & Rights Boundary |
| :-------- | :------------------- | :------ | :---------------------- |
| [`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9) | Commit `ceba3880af555129b5278e056a0c20f2fb5a0ba9` | **CC0-1.0** (Public Domain Dedication) | Upstream source for the 74 original UI tasks and the deterministic generator used to create 66 extension tasks (`tasks/`). Full license text in [docs/UPSTREAM-ERP-BENCH-LICENSE](docs/UPSTREAM-ERP-BENCH-LICENSE). |
| [Odoo Community](https://github.com/odoo/odoo/blob/19.0/LICENSE) | `19.0-20261203` | **LGPL-3.0** | Run as an external containerized ERP service accessed solely via JSON-2 RPC / HTTP; not linked into first-party code. Individual addons carry their own module manifests. |
| [PostgreSQL](https://www.postgresql.org/about/licence/) | `18.7` | **PostgreSQL License** | External containerized relational database backing Odoo 19 template cloning and terminal-state grading. |
| [`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B) | Revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a` | **Apache-2.0** | Open-weight base model for `G0`, `G2`, `G3`, and `G4` experiments. Not redistributed in this repository. |
| [PyTorch](https://github.com/pytorch/pytorch/blob/main/LICENSE) | `2.14.1+cu130` | **BSD-3-Clause** | Training runtime dependency (not bundled). |
| [Transformers](https://github.com/huggingface/transformers/blob/main/LICENSE) | `5.27.0` | **Apache-2.0** | Model loading, tokenization, and `Trainer` loop (not bundled). |
| [PEFT](https://github.com/huggingface/peft/blob/main/LICENSE) | `0.22.0` | **Apache-2.0** | LoRA adapter configuration and training (not bundled). |
| [Liger-Kernel](https://github.com/linkedin/Liger-Kernel/blob/main/LICENSE) | `0.8.6` | **BSD-2-Clause** | Fused linear cross-entropy loss kernel (not bundled). |
| [Flash Linear Attention (`fla`)](https://github.com/fla-org/flash-linear-attention/blob/main/LICENSE) | `0.6.1` | **MIT** | Linear-attention kernels for Qwen3.5 Gated DeltaNet layers (not bundled). |
| [vLLM](https://github.com/vllm-project/vllm/blob/main/LICENSE) | `0.35.0` | **Apache-2.0** | OpenAI-compatible BF16 + LoRA inference serving engine (not bundled). |
| [`odoo-client-lib`](https://pypi.org/project/odoo-client-lib/) | `2.0.0` | **LGPL-3.0** | Python client installed in user virtualenv (`scripts/host-requirements.txt`) for Odoo JSON-2 RPC calls. |
| [Unsloth](https://github.com/unslothai/unsloth) | `2026.12.6` (optional env companion) | **Apache-2.0 / AGPL-3.0** (per component) | Listed in `training/requirements-gpu.txt` as environment companion; the primary training loop in `training/train_qwen35_lora.py` directly invokes `Transformers + PEFT + Liger-Kernel`. Verify component licenses before commercial integration. |
| External Frontier Model APIs (`G1` / `D3` teacher) | `codex/gpt-6.2-sol` | Provider Terms of Service | Used as an external zero-shot reference (`G1`) and post-hoc baseline teacher (`D3`). Commercial deployments should use customer-authorized model endpoints permitting derivative training. |
