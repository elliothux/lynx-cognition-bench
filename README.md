# Lynx Cognition Bench

**A Controlled Benchmark for Real-World Workplace Know-How Distillation**  
*With just **60** real workplace demonstrations compiled by the **Lynx Cognition Engine** (**`~$30`** end-to-end cost), an open-weight **9B model (`Qwen3.5-9B`, `346 MB` LoRA)** **outperforms frontier `GPT-6.2-sol` (`~1T*` estimated total parameters) by `+17.5 pp` on enterprise tacit policy**, **nearly doubles `GPT-6.2-sol`'s Strict Pass@1 on the 50-task core rule-dense split (`26.0%` vs `14.0%`)**, and achieves **`2.67×`** over frontier post-hoc CoT and **`8×`** over its untuned base.*

[![License: MIT](https://img.shields.io/badge/Code%20License-MIT-blue.svg)](LICENSE)
[![Domain 1 Tasks: CC0-1.0](https://img.shields.io/badge/Domain%201%20Tasks-CC0--1.0-green.svg)](docs/UPSTREAM-ERP-BENCH-LICENSE)
[![Hugging Face Weights](https://img.shields.io/badge/Weights-Hugging%20Face-FFD21E?logo=huggingface&logoColor=000)](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora)

> 🌐 **Language**: **English** | [简体中文](README.zh-CN.md) · 🤗 **Trained Weights**: [`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora) · 📄 **Technical Reports**: [English Report](docs/TECHNICAL-REPORT.md) | [中文学术技术报告](docs/TECHNICAL-REPORT.zh-CN.md) | [Evaluation Protocol](docs/METHODOLOGY.md)

<p align="center">
  <img src="assets/figures/fig1_hero_ablation.svg" alt="Lynx Cognition Bench v1 Headline Controlled Ablation Results" width="100%" />
</p>

### Four Numbers That Reframe Agent Post-Training

- **9B (`60` Demos · `~$30`) vs. Frontier `GPT-6.2-sol` (`~1T*` Class)** — Public internet reports estimate the GPT-6 family at roughly `~1T` total parameters (*note: this `~1T` figure is sourced from unverified internet estimates and may be inaccurate; the exact parameter count is undisclosed*) — roughly two orders of magnitude larger than 9B. Trained on just **60** Lynx-compiled demos, `Qwen3.5-9B` (`346 MB` LoRA) **beats `GPT-6.2-sol` by `+17.5 pp` on Tacit Enterprise Policy (`82.2%` vs `64.7%`)** and **`+11.6 pp` on Overall Rubric (`83.9%` vs `72.4%`)** across all 80 live Odoo 19 tasks — and on the **50-task rule-dense core split (`Easy`, 62.5% of the benchmark)**, surges to **`91.7%` vs `59.9%` Rubric (`+31.8 pp`)** and **`26.0%` vs `14.0%` Strict Pass@1 (`1.86×`)**.
- **Exact Same 60 Trajectories: Raw Actions Collapse to `0/80`, While Lynx Jumps `8×` Over Base & `2.67×` Over Post-hoc CoT** — Holding the 60 demos and all `1,162` tool calls byte-identical, Raw Action SFT (`D2`) hits the lowest training loss (`0.185`) yet **destroys Strict Pass@1 to `0.0%` (`0/80`)** — worse than zero fine-tuning (`2/80`). Frontier Post-hoc CoT (`D3`) reaches only `6/80` (`7.5%`). Lynx Know-How (`D1`) jumps to **`16/80` (`20.0%`, `8×` vs Base, `2.67×` vs Post-hoc CoT, `p = 0.013`)**, winning **`50–19`** head-to-head (`p = 0.00024`) while slashing runaway stalls by **`53%`**.
- **The Only Signal to Break Zero on Hidden Thresholds (`0/56 → 17/28`)** — `GPT-6.2-sol`, Base 9B, Raw Action SFT, and Frontier Post-hoc CoT **all scored `0/56`** on tiered down-payment policies. Lynx-distilled 9B is the sole model to internalize the hidden `$2,000 → 40%` branch (`17/28`, `60.7%` on `TIER_DP_B`).
- **Order-of-Magnitude Cost & Deployment Advantage** — No 100K-sample annotation farm, no multi-node cluster: **`60` real demos + `67 min` on 1× A100 + `~$30` total build cost** yields a **`346 MB`** LoRA adapter serving privately on a **single 48GB GPU**. Data quality beats raw parameter scale.

---

## Why `Trajectory ≠ Experience`

As foundation models move from conversational assistance to autonomous professional work, training data is crossing a structural inflection point:

| Generation | Paradigm | Typical Supply | Where It Plateaus |
| :--- | :--- | :--- | :--- |
| **Data 1.0** | **Annotation** | Cleaning, labeling & classification | Scales on human labor; carries no multi-step workflow judgment |
| **Data 2.0** | **Specialized Production** | Synthetic distillation, isolated expert tasks, static historical records | Easily internalized by labs; capped by expert hours; misses live state & tacit rules |
| **Data 3.0** | **Experience Compilation** | Entering real cross-system work to compile dynamic state, judgment & verified outcomes | Requires continuous workplace understanding infrastructure (`Context Infra`) |

Most existing agent datasets still capture only isolated slices of a job:
- **Reasoning chains** teach models how to argue, *not how to execute across live software*;
- **Raw action trajectories** teach models which buttons or tools to call, *not the hidden business rules behind each decision*;
- **Tool-use logs** teach models how to query data, *not how to finish a complex task end-to-end without breaking policy*.

Real professional competence requires complete, verifiable experience — **Authentic, Long-Horizon, Specialized, Dynamic, and Verifiable** — connecting **Task Context → Evidence Investigation → Professional Judgment → Cross-System Execution → Dynamic Adjustment → Outcome Verification**.

---

## The Lynx Cognition Engine: Compiling Real Work into Model Intelligence

Turning ongoing human work into learnable training assets is not a scraping problem; it is a systems problem (**`Data Infra ≠ Context Infra`**). Capturing pixels does not understand the workspace. Aggregating logs does not reconstruct a cross-software task. Storing history does not track live valid state. Recording clicks does not capture reusable know-how.

The know-how datasets in this repository are produced by the **Lynx Cognition Engine**, built atop the lightweight autonomous compute runtime **[Open Compute](https://open-compute.dev)**:

<p align="center">
  <img src="assets/figures/fig0_lynx_engine.svg" alt="Lynx Cognition Distillation Engine and Complete Work Experience Chain" width="100%" />
</p>

- **Context Engine** *(Heterogeneous Topology Fusion)* — Unifies screen frames, native input, files, and system signals to reconstruct cross-software business objects and task structure.
- **Dynamic Cognition** *(Continuous State Modeling)* — Tracks valid live task state and working context across edits, pauses, and interleaved workflows at low overhead.
- **Experience Compiler** *(Transition & Know-How Compiler)* — Binds pre-action visible facts, confirmed organizational rules, deterministic arithmetic checks, actions, and live system feedback into reusable **SFT / RL datasets**, **executable task environments**, and **deterministic verifiers**.
- **Open Compute** ([`open-compute.dev`](https://open-compute.dev) · [`github.com/elliothux/open-compute`](https://github.com/elliothux/open-compute)) — Lightweight autonomous runtime supporting private low-overhead deployment below and deterministic reset, replay, and parallel evaluation above.

### Theoretical Foundations

The Lynx Cognition Engine is grounded in two complementary lines of recent agent-learning research:

- **Few-Shot Demonstrations + Cognition Completion ([PC Agent-E](https://arxiv.org/abs/2505.13909), ICLR 2026, GAIR Lab / SJTU; building on [PC Agent](https://arxiv.org/abs/2412.17589))**: Establishes that lightweight desktop tracking paired with *Cognition Completion* — reconstructing the decision reasoning behind human actions — turns just `312` human trajectories into a **`+141%`** relative gain on WindowsAgentArena-V2. Lynx Cognition pushes this paradigm into enterprise workflows by upgrading retroactive trajectory inference (`D3`) into **confirmed tacit business know-how and deterministic state/arithmetic grounding (`D1`)**.
- **Experience Distillation into Model Weights ([Sample-Efficient Learning from Agent Experience](https://arxiv.org/abs/2607.21051), ByteDance Seed × Monash University; alongside Microsoft Research's [OPCD](https://arxiv.org/abs/2602.12275))**: Formalizes *Experience Distillation* — internalizing structured interaction experience directly into model weights without extra rollouts — retaining **≥ `64.8%`** of in-context learning gains once the context is removed (whereas direct SFT on raw collected experience recovers only **`3.8%`**), while matching classical RL with **`≥ 9.6×`** fewer environment samples.

Aligned with David Silver & Richard S. Sutton's ***Welcome to the Era of Experience*** (2025), these foundations motivate the core thesis tested by this benchmark: **distilling verified, decision-grounded workplace experience into compact model weights outperforms raw trajectory cloning and context-only prompting by an order of magnitude.**

---

## Same Trajectories, Different Supervision: Controlled Results

The cleanest way to measure the value of experience compilation is to lock every other variable constant.

In **Lynx Cognition Bench**, all fine-tuned groups start from the **exact same 60 workplace demonstrations**, the **exact same 1,162 tool calls and live Odoo 19 responses** (`strip_reasoning(D1) == D2 == strip_reasoning(D3)`), and the **exact same open-weight 9B base model (`Qwen/Qwen3.5-9B`)**. Only one thing changes: **how the training supervision is compiled before each action.**

<p align="center">
  <img src="assets/figures/fig2_same_trajectory_mechanism.svg" alt="Controlled One-Source Three-Slice Know-How Distillation Mechanism" width="100%" />
</p>

### Key Takeaways (`v1` · Domain 1: 80 Held-Out Live Odoo 19 Tasks)

| Comparison (80 Closed-Book Live Odoo 19 Tasks) | Measured Result | What It Shows |
| :--- | :--- | :--- |
| **vs. Raw Action Trajectories (`G2 / D2`)** | **`0% → 20.0%`** Strict Pass@1 (`+19.9 pp` Policy Compliance) | Imitating recorded actions alone hits **`0/80`** strict completion despite reaching the lowest training loss (`0.185`). |
| **vs. Frontier Post-hoc CoT (`G3 / D3`)** | **`2.67×`** Strict Pass@1 (`16/80` vs `6/80`, `p = 0.013`) | Retroactive frontier rationales still miss hidden thresholds (`0/56` down-payments); Lynx adds `+5.3 pp` compliance (`50W / 19L`, `p = 0.00024`). |
| **vs. Zero-Shot Base 9B (`G0`)** | **`8×`** Strict Pass@1 (`2/80 → 16/80`) · **`+28.6 pp`** Policy | Just **60 verified workplace demos** transform an off-the-shelf 9B model into a high-compliance specialist (`53.5% → 82.2%`). |
| **vs. Frontier `GPT-6.2-sol` (`G1`, `~1T*` class)** | **`+17.5 pp`** Policy · **`+11.6 pp`** Rubric · **`1.86×`** Easy Strict | With 60 demos (`346 MB` LoRA), 9B beats closed-weight `codex/gpt-6.2-sol` (*`~1T` is an unverified internet estimate; exact count undisclosed*) globally (`82.2%` vs `64.7%` policy; `83.9%` vs `72.4%` rubric) and across all 50 rule-dense `Easy` tasks (`91.7%` vs `59.9%` rubric; `26.0%` vs `14.0%` Strict), while `G1` retains `40.0%` overall Strict via generic `Medium` screening (`93.1%`). |
| **Hidden Policy Transfer (`TIER_DP_B`)** | **`0/28 → 17/28`** (`60.7%`) | Every baseline (`G0`, `G1`, `G2`, `G3`) scored **`0/28`**; Lynx know-how compilation is the only signal that transfers the `$2,000 → 40%` rule. |
| **Total End-to-End Build Cost** | **`~$30` · 1 GPU · 67 min** | ~67 min BF16 LoRA on 1× A100 + compilation across 60 demos; the resulting **346 MB** adapter serves on a **single 48GB GPU**. |

### Inside One Task (`Task 2025`: Same Customer Flow, Opposite Billing Branches)

Under the company's hidden policy `TIER_DP_B`, orders **`>= $2,000`** require a **40% down-payment invoice** before the balance invoice, whereas orders **`< $2,000`** take a **single regular invoice**:
- **Frontier Post-hoc CoT (`D3`)** *(describes the recorded click, misses the threshold)*:
  > *"I'll post a regular invoice for Terra Media's confirmed order S00002, following the worksheet's billing plan."* → **Breaks when unseen orders cross `$2,000` (`0/28` on eval).**
- **Lynx Experience Compiler (`D1`)** *(binds visible facts directly to the confirmed rule)*:
  > *"Under TIER_DP_B, Terra Media's confirmed order S00002 totals $1,212.60 pre-tax, below the $2,000.00 threshold. I'll create and post one regular invoice with 30 Days terms and taxes cleared."* → **Generalizes to unseen orders (`17/28` on eval).**

---

## Deep Dive (`v1` · Domain 1: Enterprise ERP)

> **Multi-Domain Scope**: Enterprise ERP (Procurement & Invoicing, `60` train / `80` eval tasks) is **`v1` Domain 1**. Built on the same Experience Compiler and Open Compute foundation, upcoming releases will expand into manufacturing operations, finance & tax reconciliation, cross-border logistics, and supply-chain workflows.

### 1. All 12 Enterprise Tacit Policy Groups

Lynx know-how data outperforms Frontier Post-hoc CoT on **10 of 12** policy groups — gaining **`+20.5 pp`** on PO consolidation, **`+15.0 pp`** on stock coverage, **`+14.2 pp`** on invoice & down-payment amounts, and **`+13.8 pp`** on vendor capacity limits:

<p align="center">
  <img src="assets/figures/fig3_policy_heatmap.svg" alt="12 Enterprise Tacit Policy Groups Compliance Matrix" width="100%" />
</p>

### 2. Statistical Significance & Execution Stability (`10,000` Paired Bootstraps)

Across all 80 paired held-out tasks, Lynx data wins **66–10** vs. the 9B base, **64–12** vs. raw trajectories, and **50–19** vs. frontier post-hoc CoT (`p = 0.00024`), while cutting 25-step runaway stalls by **53%** (`19 → 9`):

<p align="center">
  <img src="assets/figures/fig4_bootstrap_and_winloss.svg" alt="Paired Bootstrap Confidence Intervals and Head-to-Head Win Loss" width="100%" />
</p>

### 3. Per-Archetype Performance & Why Training Loss Misleads

Raw-trajectory SFT (`G2`) achieves the **lowest training loss (`0.1851`)** yet scores **`0.0%` (`0/80`) Strict Pass@1** — memorizing tool syntax without policy transfer. Raising explicit policy coverage in training data from `0% → 14.3% → 43.9%` drives Easy Rubric to **`91.7%`** (reaching **`99.0%`** on Net-30 invoicing):

<p align="center">
  <img src="assets/figures/fig5_archetypes_and_efficiency.svg" alt="Per-Archetype Breakdown and Supervision Density vs Generalization" width="100%" />
</p>

### 4. Summary Leaderboard (`80` Held-Out Closed-Book Tasks)

All 5 groups run on identical pre-baked PostgreSQL 18.7 / Odoo 19.0 task databases (`anchor_date = 2026-12-11`), the same frozen 9-tool contract, `temperature = 0.0`, `MAX_STEPS = 25`, `Pass@1`, with **0 unresolved infrastructure errors**.

| Group | Data / Baseline (`Same 60 Trajectories, 1,162 Turns`) | Tacit Policy | Rubric | Easy (`50`) | Medium (`30`) | Strict Pass@1 | DP (`DP_A / DP_B`) | Avg Steps | Stalls (`25`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **G4 (Lynx)** | `Qwen3.5-9B` + **D1 Lynx Know-How Data** | **82.18%** | **83.91%** | **91.72%** | 70.90% | **20.00%** (`16/80`) | **17/56** (`0/28` · `17/28`) | 18.21 | 9 |
| **G3 (Post-hoc)** | `Qwen3.5-9B` + **D3 Frontier Post-hoc CoT** | 76.89% | 79.62% | 85.02% | 70.61% | 7.50% (`6/80`) | 0/56 (`0/28` · `0/28`) | 19.14 | 15 |
| **G2 (Raw Traj)** | `Qwen3.5-9B` + **D2 Raw Action Trajectories** | 62.32% | 66.16% | 72.13% | 56.21% | 0.00% (`0/80`) | 0/56 (`0/28` · `0/28`) | 17.81 | 19 |
| **G0 (Base 9B)** | `Qwen3.5-9B` Zero-Shot Base | 53.54% | 62.38% | 61.57% | 63.73% | 2.50% (`2/80`) | 0/56 (`0/28` · `0/28`) | 16.10 | 6 |
| **G1 (Frontier)** | `codex/gpt-6.2-sol` Zero-Shot Reference | 64.69% | 72.36% | 59.91% | **93.12%** | **40.00%** (`32/80`) | 0/56 (`0/28` · `0/28`) | **7.94** | **0** |

> For full statistical tables, non-down-payment generalization (`+5.20 pp` Tacit, `15/60` vs `6/60` Strict across the 60 non-DP tasks), and per-case error audits, see the **[English Technical Report](docs/TECHNICAL-REPORT.md)** or **[中文学术技术报告](docs/TECHNICAL-REPORT.zh-CN.md)**.

---

## Frequently Asked Technical Questions

### 1. Why not just put all business rules into Skills, Prompts, or RAG instead of fine-tuning model weights?

Two compounding bottlenecks limit context-only approaches in real enterprise workflows:
- **Tacit know-how rarely exists as a clean Skill**: Real operational rules (e.g., supplier capacity caps tucked into `Internal Notes`, cross-system exception handling, tiered billing habits) live in how experienced staff actually work rather than in exhaustive, ambiguity-free manuals. The **Lynx Cognition Engine** surfaces and confirms those decision branches directly from live work.
- **High-density rules degrade in context**: **[IFScale](https://arxiv.org/abs/2507.11538)** (Distyl AI) evaluated 20 frontier models under dense concurrent constraints and showed adherence falling to ~`68%` at 500 constraints with systematic omissions. **[RuleArena](https://arxiv.org/abs/2412.08972)** (ACL 2025) similarly documented widespread rule-omission and arithmetic failures even when all rules are supplied in context. Conversely, **[OPCD](https://arxiv.org/abs/2602.12275)** (Microsoft Research) and **[Experience Distillation](https://arxiv.org/abs/2607.21051)** demonstrate that internalizing contextual rules and experience into model weights substantially outperforms context-only dependence (with Experience Distillation retaining ≥ `64.8%` of in-context gains vs. just `3.8%` for direct raw-experience SFT).
- **Weights + Skills work together**: Consistent with **[ACE](https://arxiv.org/abs/2510.04618)** (ICLR 2026), **[Agent KB](https://arxiv.org/abs/2507.06229)**, and **[COLLEAGUE.SKILL](https://arxiv.org/abs/2605.31264)**, Lynx compiles the same confirmed know-how into **model weights** (for stable multi-step investigation and judgment habits), **auditable Skills / lookup tables** (for fast-changing constants), and **deterministic verifiers** (for exact financial math).

### 2. Why does fine-tuning directly on raw recorded action trajectories (`D2`) fail — or even hurt performance?

In our controlled ablation, Raw Action-Trajectory SFT (`G2`) achieves the lowest training loss (`0.1851`), yet **drops Strict Pass@1 to `0.00%` (`0/80`)** — worse than the zero-shot 9B base (`2.50%`, `2/80`) — while tripling 25-step runaway stalls (`6 → 19`).

This directly reproduces a well-documented failure mode across agent post-training research: **[ProCUA-SFT](https://arxiv.org/abs/2606.17321)** (NVIDIA) found that fine-tuning `UI-TARS 7B` directly on `22.5K` raw human `AgentNet` trajectories **degraded OSWorld success from `26.3%` down to `8%–10%`**, whereas curated causal alignment raised it to `45.0%`. Similarly, **[Experience Distillation](https://arxiv.org/abs/2607.21051)** showed across 749 software-engineering and interactive tasks that direct SFT on raw collected experience recovers only **`3.8%`** of in-context learning gains. **[PC Agent](https://arxiv.org/abs/2412.17589)** / **[PC Agent-E](https://arxiv.org/abs/2505.13909)** (ICLR 2026) and **[OpenCUA](https://arxiv.org/abs/2508.09123)** (NeurIPS 2025) further corroborate that compact, state-grounded reasoning supervision vastly outperforms raw action cloning.

### 3. Why isn't frontier post-hoc CoT distillation (`D3`) already sufficient?

When a frontier model (`codex/gpt-6.2-sol`) retroactively explains recorded actions under strict causal masking (`D3`), it learns tool syntax (`76.89%` tacit, `6/80` strict) but **cannot recover unstated company thresholds** (`0/16` down-payment thresholds in training data; `0/56` on closed-book eval). Compiling confirmed workplace know-how (`D1`) adds **`+5.29 pp` tacit compliance** (`p = 0.00024`), **`2.67×` strict Pass@1** (`16/80` vs `6/80`, `p = 0.0129`), and breaks through `0/28 → 17/28` on `TIER_DP_B`. Even after **excluding all 20 down-payment tasks**, `G4` still beats `G3` by **`+5.20 pp` tacit** and **`2.5×` strict Pass@1** (`15/60` vs `6/60`) across the remaining 60 tasks.

Recent faithfulness literature explains exactly why: Peng et al. (**[Measuring and Mitigating Post-hoc Rationalization in Reverse CoT](https://arxiv.org/abs/2602.14469)**) prove that synthesizing CoT backward from known input-outcome pairs creates **post-hoc rationalization and train-inference mismatch**, as the teacher anchors on the observed action rather than deriving it from pre-action cues (removing this anchoring improves student distillation by up to `10` points). Arcuschin et al. (**[CoT Reasoning in the Wild Is Not Always Faithful](https://arxiv.org/abs/2503.08679)**) likewise show that even frontier thinking models produce implicit post-hoc rationalizations on natural prompts, confirming that retroactive CoT cannot substitute for grounded decision rules.

### 4. Frontier models keep improving (`G1` scored `40%` Strict) — why distill into compact open-weight models?

Frontier models excel at general reasoning (`G1`: `93.12%` on explicit `Medium` screening), yet lack organization-private rules (`64.69%` tacit compliance, `0/56` down-payment checks). **[APEX-Accounting](https://arxiv.org/abs/2607.27189)** (Mercor × Ramp) similarly found that across 160 private accounting workflows, 9 frontier models top out at `2.6%` `Pass^8`. This echoes David Silver & Richard S. Sutton's ***Welcome to the Era of Experience*** (2025): static internet pre-training is plateauing, and real-world agent progress increasingly depends on grounded, feedback-verified experience. Moreover, **[Experience Distillation](https://arxiv.org/abs/2607.21051)** achieves **`≥ 9.6×`** higher sample efficiency than classical RL — with Lynx, distilling confirmed know-how into a `9B` open-weight model costs **`~$30`**, runs privately on a single `48GB` GPU, and the compiled experience assets carry forward cleanly as stronger base models arrive.

### 5. Why evaluate via 9 structured ERP tools instead of GUI clicks — and how is zero test leakage ensured?

- **Decoupling planning from visual grounding (established consensus)**: Both **[Agent S2](https://arxiv.org/abs/2504.00906)** (Simular Research) and **[GUI-360°](https://arxiv.org/abs/2511.04307)** (Microsoft Research) demonstrate that coupling high-level task reasoning with pixel-level UI localization inside a single monolithic model creates severe interference, motivating decoupled evaluation across hybrid GUI + API action spaces. Evaluating over live Odoo 19 JSON-2 RPC tools cleanly isolates **business judgment & tacit policy compliance** from browser DOM/pixel jitter, with all 5 groups sharing the exact same frozen 9-tool contract.
- **Strict, verifiable isolation**: Train (`60`) and eval (`80`) task IDs are strictly disjoint with per-task salted SKUs/references; the rule bank is compiled exclusively from training confirmations without touching any eval files; all slices pass `0/1,162` violations on causal leakage audits (verified via `python3 -B scripts/verify_provenance.py`).

### 6. If a company's policy changes tomorrow, do we have to retrain from scratch?

No. Aligned with **[ACE](https://arxiv.org/abs/2510.04618)** (incremental playbook evolution without full rewrites), **[RuleArena](https://arxiv.org/abs/2412.08972)** (deterministic tools for exact rules/math), and **[COLLEAGUE.SKILL](https://arxiv.org/abs/2605.31264)** (separating stable mental-model capability tracks from versioned behavioral rules), enterprise knowledge is layered by rate of change: volatile constants (e.g., fee amounts, approval caps) live in versioned lookup tables and live ERP master data for same-day updates; exact formulas live in deterministic `Decimal` verifiers; and stable cross-system investigation and multi-step planning habits live in lightweight `346 MB` LoRA adapters (~`67 min` on 1 GPU when an incremental refresh is desired).

---

## Observed Boundaries & Roadmap

We publish all raw predictions, `80` full `G4` interaction trajectories, and failure analyses so every limitation is transparent (full analysis in [Technical Report §6–§7](docs/TECHNICAL-REPORT.md)):

- **Opaque Fixed Constants (`TIER_DP_A`)**: `G4` learned percentage down payments (`TIER_DP_B`, `17/28`) yet scored `0/28` on an arbitrary fixed `$250` fee (`TIER_DP_A`) — exact numeric constants belong in explicit lookup tables.
- **Neural Arithmetic & 4-Stage Horizon**: `20` tasks failed margin floors (11 via arithmetic/planning errors, 9 lacking valid sales revenue), and `7/10` tasks in the longest 4-stage archetype (`07_mixed_invoicing`) omitted final invoicing — motivating deterministic `Decimal` checks and stage checklists in hybrid runtimes.
- **Single Seed & Step Budget**: `v1` evaluates `seed = 42` at fixed 5 epochs (`55` vs `45` optimizer steps due to longer policy rationales); multi-seed (`43, 44`), fixed-step ablations, and additional enterprise domains are slated for subsequent releases.

---

## How to Verify

All 140 tasks, the 3 same-trajectory datasets (`D1 / D2 / D3`), all 400 raw evaluation logs, the full training & evaluation pipeline, and **all 3 trained `Qwen3.5-9B` LoRA adapters (🤗 [`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora), with `G4_s42` at repo root and `G3_s42` / `G2_s42` under `controls/`)** are open. **Copy either prompt below and paste it into any AI (Claude Code, Codex, Cursor, Antigravity, OpenCode, etc.)** to verify everything independently:

### 1. Quick Audit on Published Data (No GPU or Docker — ~1 Minute)

Audits dataset integrity, confirms that `D1 / D2 / D3` share byte-identical action trajectories, checks for test leakage or causal violations, and recomputes every metric and p-value from raw logs.

```text
Please independently verify the integrity and claims of https://github.com/elliothux/lynx-cognition-bench (use the current directory if already cloned, otherwise git clone it first). Do not trust the numbers in the README at face value — run the checks yourself and give me a concise audit verdict:

1. Run `python3 -B scripts/verify_provenance.py` to verify all 140 tasks, strict train/eval disjointness, the `strip_reasoning(D1) == D2 == strip_reasoning(D3)` byte-identical trajectory invariant, and all 400 official eval records (0 infra errors).
2. Create a Python virtualenv, install `scripts/host-requirements.txt`, and run:
   - Offline unit tests: `.venv/bin/python -B -m unittest discover -s tests -v`
   - Pre-training leakage & causal-leak audit: `.venv/bin/python -B -m audit.audit_sft_slices --slices d1 d2 d3 --out work/audit-check`
   - 10,000-bootstrap statistical recomputation: `.venv/bin/python -B -m eval.compute_d1v2_s42_report --g4-v2-jsonl reports/eval-causal-d1v2-s42/G4_s42.jsonl --out-json work/repro_comparison.json --out-md work/repro_comparison.md`
3. Spot-check raw records in `datasets/d1_lynx_distilled.jsonl`, `datasets/d2_raw_action.jsonl`, `datasets/d3_posthoc_cot.jsonl`, and `reports/eval-causal-d1v2-s42/G4_s42.jsonl`, and confirm that the recomputed statistics match every headline claim in `README.md` (Strict Pass@1, Tacit Policy, Overall Rubric, p-values, Win/Tie/Loss).
4. Summarize in plain English: pass/fail per check, whether any leakage or discrepancy exists, and your independent assessment of the benchmark's conclusions.
```

### 2. Evaluate Our Published Weights Live — or Post-Train From Scratch (1× GPU + Docker)

Download our published LoRA adapters from Hugging Face (`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`) to skip training and run live Odoo 19 closed-book evaluation immediately, or fine-tune `Qwen/Qwen3.5-9B` yourself from scratch (~67 min on 1× A100-80GB, ~$30 total compute).

```text
Please independently evaluate https://github.com/elliothux/lynx-cognition-bench against live Odoo 19 on this GPU + Docker machine (git clone it first if not already present). First ask me which path I prefer:
- Path A (Fastest — skip training): download the published LoRA adapters via `hf download lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora --local-dir work/hf-adapters` (root is G4_s42; controls/G3_s42 and controls/G2_s42 are the baselines);
- Path B (Retrain from scratch): install `training/requirements-gpu.txt` and run BF16 LoRA post-training on `Qwen/Qwen3.5-9B` via `training/train_qwen35_lora.py` on `datasets/d1_lynx_distilled.jsonl` (`--group G4 --seed 42 --per-device-batch-size 4 --split-overflow-turns --expected-turns 1162 --use-liger --output-dir work/checkpoints/G4_repro`), plus optional controls G2/G3 if I confirm extra GPU budget.

Once the adapter is ready, execute step by step:
1. Run `python3 -B scripts/verify_provenance.py` to confirm dataset integrity.
2. Boot the live Odoo Community 19.0 + PostgreSQL 18.7 evaluation pool (`eval.bootstrap_eval_base`, `docker compose -p lynx-bench-eval -f eval/compose.eval-pool.yaml up -d`, `eval.prebake_eval_templates --workers 4`), serve the LoRA adapter via `eval/serve_vllm_qwen35.sh` (vLLM 0.35.0), and run `eval.run_eval_matrix` across all 80 closed-book test tasks.
3. Recompute the 10,000-bootstrap comparison via `eval.compute_d1v2_s42_report` on the live eval results, compare against the published baselines in `reports/`, and report whether G4's Strict Pass@1, Tacit Policy, and Overall Rubric gains are reproduced.
```

<details>
<summary><b>Manual CLI Commands (For Direct Terminal Execution)</b></summary>

#### 1. Offline Verification & Figure Regeneration (No GPU / Docker)
```bash
# Cryptographically verify all 140 tasks, eval contract, rule bank, D1/D2/D3 invariant & 400 eval runs (stock Python 3)
python3 -B scripts/verify_provenance.py

# Regenerate all bilingual SVG figures (EN & zh-CN) directly from reports/
python3 -B scripts/generate_figures.py

# Run offline unit tests, SFT audit, and 10,000-bootstrap statistical comparison
python3 -m venv .venv && .venv/bin/pip install -r scripts/host-requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m audit.audit_sft_slices --slices d1 d2 d3 --out work/audit-check
.venv/bin/python -B -m eval.compute_d1v2_s42_report \
  --g4-v2-jsonl reports/eval-causal-d1v2-s42/G4_s42.jsonl \
  --out-json work/repro_comparison.json --out-md work/repro_comparison.md
```

#### 2. Download Published LoRA Weights (or Reproduce BF16 LoRA Fine-Tuning, ~67 min)
```bash
# Option A: Download all 3 trained LoRA adapters from Hugging Face (G4_s42 at root, G3_s42 & G2_s42 in controls/)
hf download lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora --local-dir work/hf-adapters

# Option B: Reproduce BF16 LoRA fine-tuning from scratch (Qwen/Qwen3.5-9B, ~67 min on 1× A100-80GB)
uv pip install --python .venv/bin/python --override training/requirements-gpu.txt -r training/requirements-gpu.txt
.venv/bin/python -B training/train_qwen35_lora.py \
  --group G4 --dataset datasets/d1_lynx_distilled.jsonl \
  --seed 42 --per-device-batch-size 4 --split-overflow-turns \
  --expected-turns 1162 --use-liger --output-dir work/checkpoints/G4_s42
```

#### 3. Run Live Closed-Book Odoo 19 Evaluation (Docker + vLLM 0.35.0)
```bash
.venv/bin/python -B -m eval.bootstrap_eval_base
docker compose -p lynx-bench-eval -f eval/compose.eval-pool.yaml up -d
.venv/bin/python -B -m eval.prebake_eval_templates --workers 4
export VLLM_API_KEY="local-eval-key"
bash eval/serve_vllm_qwen35.sh   # Terminal 1
.venv/bin/python -B -m eval.run_eval_matrix --groups eval/groups.example.json --group G4_s42 --results-dir work/eval-run --workers 4
```

</details>

<details>
<summary><b>Repository Layout</b></summary>

```text
lynx-cognition-bench/
├── README.md / README.zh-CN.md  # Bilingual visual overviews & quickstart
├── assets/figures/              # 6 EN + 6 zh-CN data-driven SVG charts (scripts/generate_figures.py)
├── docs/
│   ├── TECHNICAL-REPORT.md      # Paper-style English technical report
│   ├── TECHNICAL-REPORT.zh-CN.md# Paper-style Chinese technical report
│   ├── METHODOLOGY.md           # Formal evaluation & ablation protocol
│   └── UPSTREAM-ERP-BENCH-LICENSE # Upstream CC0-1.0 license
├── datasets/                    # Controlled SFT slices (D1, D2, D3 + archive for rule-bank verification)
├── tasks/                       # Domain 1 frozen 140 tasks (74 upstream erp-bench + 66 generated)
├── manifests/                   # provenance.json (SHA-256 ledger), runtime params & step traceability
├── compiler/ audit/ training/   # Data compiler, pre-training auditor & BF16 LoRA trainer
├── tools/ env/ eval/            # Frozen 9-tool contract, Odoo 19 RPC tools, Docker pool & stats
├── scripts/ tests/              # Provenance verifier, figure generator, dataset builder & unit tests
└── reports/                     # Official v1 results (400 episodes, 80 G4 interactions, checkpoint manifests)
```

</details>

---

## Attribution, Referenced Repositories & Papers

### Domain 1 Task Source (`tasks/`)

The `tasks/` directory bundles **only the 140 procurement & invoicing tasks** used in `v1` (not the full 300-task upstream repository):
- **74 upstream tasks** selected from `tasks_ui/` of **[`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9)** (`CC0-1.0`) across 8 procurement/invoicing archetypes (pinned version recorded in [manifests/provenance.json](manifests/provenance.json)).
- **66 deterministic extension tasks** (`2300`–`2365`) generated from the same upstream `generate-tasks` solver (`seed=20261209`, 8 workers; verified deterministic via `scripts/erp-extension.toml`).
- **Minimal environment adaptation**: Only container-isolation connection/env-var paths in `setup_scenario.py` and `checks.py` were adapted; all grading rules, formulas, and weights remain untouched.

### Referenced Open-Source Repositories

- **[`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9)** (`CC0-1.0`) — Domain 1 upstream task suite & solver.
- **[`elliothux/open-compute`](https://github.com/elliothux/open-compute)** ([`open-compute.dev`](https://open-compute.dev)) — Lightweight autonomous compute foundation.
- **[`odoo/odoo`](https://github.com/odoo/odoo)** (`LGPL-3.0`, Community `19.0`) & **[`postgres/postgres`](https://github.com/postgres/postgres)** (`PostgreSQL License`, `18.7`) — Live ERP & database evaluation environment.
- **[`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B)** (`Apache-2.0`) — Open-weight 9B base model.
- **[`huggingface/transformers`](https://github.com/huggingface/transformers)** (`Apache-2.0`, `5.27.0`), **[`huggingface/peft`](https://github.com/huggingface/peft)** (`Apache-2.0`, `0.22.0`), **[`linkedin/Liger-Kernel`](https://github.com/linkedin/Liger-Kernel)** (`BSD-2-Clause`, `0.8.6`), **[`fla-org/flash-linear-attention`](https://github.com/fla-org/flash-linear-attention)** (`MIT`, `0.6.1`), **[`vllm-project/vllm`](https://github.com/vllm-project/vllm)** (`Apache-2.0`, `0.35.0`), and **[`odoo/odoo-client-lib`](https://github.com/odoo/odoo-client-lib)** (`LGPL-3.0`, `2.0.0`).

First-party code and documentation are released under the **MIT License** ([LICENSE](LICENSE)); full third-party license details are in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

### Referenced Research Papers (18 Core Papers)

1. **APEX-Accounting** — Mercor × Ramp ([arXiv:2607.27189](https://arxiv.org/abs/2607.27189))
2. **RuleArena** — *RuleArena: A Benchmark for Rule-Guided Reasoning with LLMs in Real-World Scenarios*, ACL 2025 ([arXiv:2412.08972](https://arxiv.org/abs/2412.08972))
3. **IFScale** — Distyl AI, *How Many Instructions Can LLMs Follow at Once?* ([arXiv:2507.11538](https://arxiv.org/abs/2507.11538))
4. **OPCD** — Microsoft Research, *On-Policy Context Distillation for Language Models* ([arXiv:2602.12275](https://arxiv.org/abs/2602.12275))
5. **Experience Distillation** — Gou et al., *Sample-Efficient Learning from Agent Experience* ([arXiv:2607.21051](https://arxiv.org/abs/2607.21051))
6. **ProCUA-SFT** — NVIDIA, *ProCUA-SFT Technical Report* ([arXiv:2606.17321](https://arxiv.org/abs/2606.17321))
7. **PC Agent** — He et al. (GAIR-NLP), *PC Agent: While You Sleep, AI Works — A Cognitive Journey into Digital World* ([arXiv:2412.17589](https://arxiv.org/abs/2412.17589))
8. **PC Agent-E** — *Efficient Agent Training for Computer Use*, ICLR 2026 ([arXiv:2505.13909](https://arxiv.org/abs/2505.13909))
9. **OpenCUA** — *OpenCUA: Open Foundations for Computer-Use Agents*, NeurIPS 2025 ([arXiv:2508.09123](https://arxiv.org/abs/2508.09123))
10. **Reverse CoT Post-hoc Rationalization** — Peng et al., *Measuring and Mitigating Post-hoc Rationalization in Reverse Chain-of-Thought Generation* ([arXiv:2602.14469](https://arxiv.org/abs/2602.14469))
11. **CoT Unfaithfulness in the Wild** — Arcuschin et al., *Chain-of-Thought Reasoning in the Wild Is Not Always Faithful* ([arXiv:2503.08679](https://arxiv.org/abs/2503.08679))
12. **Agent S2** — Agashe et al. (Simular Research), *Agent S2: A Compositional Generalist-Specialist Framework for Computer Use Agents* ([arXiv:2504.00906](https://arxiv.org/abs/2504.00906))
13. **GUI-360°** — Mu et al. (Microsoft Research), *GUI-360°: A Comprehensive Dataset and Benchmark for Computer-Using Agents* ([arXiv:2511.04307](https://arxiv.org/abs/2511.04307))
14. **Activity Frames** — *Activity Frames: Deterministic Screen-Activity Compilation for Agent Memory and Replay* ([arXiv:2608.05784](https://arxiv.org/abs/2608.05784))
15. **FOCAL** — *FOCAL: Filtered On-device Continuous Activity Logging for Efficient Personal Desktop Summarization* ([arXiv:2604.19541](https://arxiv.org/abs/2604.19541))
16. **Agent KB** — *Agent KB: Leveraging Cross-Domain Experience for Agentic Problem Solving* ([arXiv:2507.06229](https://arxiv.org/abs/2507.06229))
17. **ACE** — *Agentic Context Engineering (ACE): Evolving Contexts for Self-Improving Language Models*, ICLR 2026 ([arXiv:2510.04618](https://arxiv.org/abs/2510.04618))
18. **COLLEAGUE.SKILL** — Zhou et al., *COLLEAGUE.SKILL: Automated AI Skill Generation via Expert Knowledge Distillation* ([arXiv:2605.31264](https://arxiv.org/abs/2605.31264)); see also David Silver & Richard S. Sutton, *Welcome to the Era of Experience* (2025, MIT Press preview).

---

## Citation

```bibtex
@misc{lynx_cognition_bench_2026,
  title        = {Lynx Cognition Bench: A Controlled Benchmark for Real-World Workplace Know-How Distillation},
  author       = {{Lynx Cognition Team}},
  year         = {2026},
  howpublished = {\url{https://github.com/elliothux/lynx-cognition-bench}},
  note         = {v1 Domain 1 (Enterprise ERP) built on agentic-labs/erp-bench (CC0-1.0) with live Odoo Community 19.0 and PostgreSQL 18.7}
}
```
