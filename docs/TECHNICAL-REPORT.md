# Lynx Cognition Bench (`v1`): A Controlled Benchmark for Real-World Workplace Know-How Distillation

**Lynx Cognition Team** · *Technical Report v1.0 (December 2026)*  
Code, Tasks & Datasets: [`github.com/elliothux/lynx-cognition-bench`](https://github.com/elliothux/lynx-cognition-bench) · Trained LoRA Weights: 🤗 [`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora) · [中文学术技术报告](TECHNICAL-REPORT.zh-CN.md)

---

## Abstract

Fine-tuning compact open-weight models from human work demonstrations is a promising route toward deployable enterprise agents, yet existing pipelines rarely isolate how **training-data supervision quality** affects downstream policy generalization. We introduce **Lynx Cognition Bench (`v1`)**, a strictly controlled benchmark that holds the base model (`Qwen/Qwen3.5-9B`), observed action-observation trajectories (`60` tasks, `1,162` live-verified turns), and closed-book evaluation protocol strictly constant while varying only the pre-action supervision compiled from the same recordings: **Raw Action-Trajectory SFT (`D2`)**, **Frontier Step-Wise Causal Post-hoc CoT Distillation (`D3`)**, and **Lynx Policy-Grounded Distillation (`D1`)**. On `v1` **Domain 1** — `80` held-out closed-book enterprise ERP procurement and invoicing tasks (`50` Easy, `30` Medium) executed against live `Odoo Community 19.0 + PostgreSQL 18.7` with deterministic terminal-state grading — Lynx training data (`G4`) raises tacit policy compliance from `53.54%` (zero-shot base `G0`) to **`82.18%`** (`+28.63 pp`) and multiplies strict Pass@1 by **`8×`** (`2.50% → 20.00%`). Remarkably, with only **`60`** demonstrations and a **`346 MB`** LoRA adapter, the fine-tuned **`9B`** model (`G4`) outperforms a zero-shot closed-weight frontier flagship (`codex/gpt-6.2-sol`, ~1T total parameters per unverified public internet estimates — exact count undisclosed and may be inaccurate; `G1`) by **`+17.49 pp`** on global tacit policy compliance (`82.18%` vs `64.69%`, 95% CI `[+7.18, +27.37]`) and **`+11.55 pp`** on overall rubric score (`83.91%` vs `72.36%`, 95% CI `[+2.00, +21.13]`) — while on the 50-task rule-dense `Easy` split (62.5% of the benchmark), `G4` surpasses `G1` by **`+31.81 pp`** on rubric (`91.72%` vs `59.91%`) and nearly **`2×`** on strict Pass@1 (`26.00%` vs `14.00%`; `G1` retains `40.00%` global strict Pass@1 via explicit `Medium` screening). Compared against raw-trajectory SFT (`G2`: `62.32%` tacit, `0.00%` strict Pass@1), `G4` gains `+19.85 pp` tacit compliance (`p = 1.00e-9`) and `+20.00 pp` strict Pass@1 (`16/80` vs `0/80`, `p = 3.05e-5`). Compared against frontier post-hoc CoT distillation on identical trajectories (`G3`: `76.89%` tacit, `7.50%` strict Pass@1), `G4` delivers an additional **`+5.29 pp`** tacit compliance (paired 95% CI `[+0.95, +9.75]`, task sign test `50W / 19L / 11T`, `p = 0.000244`), **`2.67×`** strict end-to-end Pass@1 (`16/80` vs `6/80`, exact McNemar `p = 0.01294`), and breaks through from `0/28` to **`17/28` (`60.71%`)** on hidden percentage down-payment thresholds — at a total end-to-end compilation and single-GPU BF16 LoRA build cost of roughly **`$30`** (`67.11` minutes on 1× A100-80GB). We also report fine-grained failure modes where a pure 9B parameter model remains limited (opaque fixed constants, neural margin arithmetic, four-stage long-horizon omission, and tool-error self-recovery) and release all frozen tasks, SFT slices, audit scripts, and `400` evaluation episodes for full verification.

---

## 1. Introduction

Training-data supply for agentic AI is shifting across three structural regimes: from **Data 1.0** (human annotation and labeling) and **Data 2.0** (synthetic distillation, isolated expert prompts, and static historical logs) toward **Data 3.0 — Workplace Experience Compilation**. Existing agent datasets predominantly capture fragmented sub-skills: reasoning chains lack real software execution, raw computer-use trajectories lack business judgment, and tool-use logs lack end-to-end verification. In short, **`Trajectory ≠ Experience`**: real-world professional work requires authentic, long-horizon, domain-specialized, dynamic, and verifiable experience linking `Task Context → Evidence Investigation → Professional Judgment → Cross-System Execution → Dynamic Adjustment → Outcome Verification`.

Capturing such experience is itself a systems problem (**`Data Infra ≠ Context Infra`**). Recording screen pixels does not reconstruct cross-software business entities, and storing raw event logs does not maintain valid live task state across edits and interruptions. The know-how datasets evaluated in this report are compiled by the **Lynx Cognition Distillation Engine** — comprising the **Context Engine** (heterogeneous multi-source topology fusion), **Dynamic Cognition** (continuous live task-state modeling), and **Experience Compiler** (binding visible pre-action facts, confirmed organizational rules, deterministic arithmetic, actions, and real feedback into learnable SFT/RL datasets and resettable environments) — running atop the lightweight autonomous compute runtime **[Open Compute](https://open-compute.dev)**.

**Theoretical Foundations.** Our distillation paradigm builds directly on two complementary pillars of agent-learning research: (1) **[PC Agent-E](https://arxiv.org/abs/2505.13909)** (ICLR 2026, GAIR Lab; building on **[PC Agent](https://arxiv.org/abs/2412.17589)**), which showed that pairing lightweight desktop tracking with *Cognition Completion* yields a `+141%` relative gain on WindowsAgentArena-V2 from only `312` human demonstrations — and which Lynx extends from post-hoc reasoning inference (`D3`) to confirmed organizational know-how grounding (`D1`); and (2) **[Sample-Efficient Learning from Agent Experience](https://arxiv.org/abs/2607.21051)** (ByteDance Seed × Monash, alongside Microsoft Research's **[OPCD](https://arxiv.org/abs/2602.12275)**), which formalizes *Experience Distillation* into model weights, retaining ≥ `64.8%` of in-context learning gains versus only `3.8%` for direct raw-experience SFT with ≥ `9.6×` higher sample efficiency than classical RL. Together with Silver & Sutton's *Welcome to the Era of Experience* (2025), these findings motivate isolating supervision quality under identical trajectories.

<p align="center">
  <img src="../assets/figures/fig0_lynx_engine.svg" alt="Figure 0: Lynx Cognition Distillation Engine and Complete Work Experience Chain" width="100%" />
</p>

This architectural distinction yields a sharp, falsifiable empirical question: *when the underlying workplace demonstrations, tool actions, live ERP observations, and base model are held strictly identical, how much does **workplace know-how compilation (`D1`)** outperform **raw action-trajectory imitation (`D2`)** and **frontier step-wise post-hoc CoT distillation (`D3`)**?*

**Contributions of `v1`**:
1. **Strict One-Source, Three-Slice Controlled Ablation (`strip_reasoning(D1) == D2 == strip_reasoning(D3)`)**: All three datasets share byte-identical 60-task trajectories (`1,162` turns, `60/60` tasks and `3,086/3,086` checks passing live Odoo replay) and train identical 248-module BF16 LoRA adapters on `Qwen/Qwen3.5-9B`.
2. **Extensible Live-Database Closed-Book Evaluation Suite**: `v1` introduces **Domain 1 (Enterprise ERP: Procurement & Invoicing)** built atop `agentic-labs/erp-bench` (`CC0-1.0`, `140` frozen tasks = `60` train / `80` eval, `7,379` deterministic checks) on real `Odoo 19.0 + PostgreSQL 18.7` with a frozen 9-tool contract and opaque billing-tier codes.
3. **Full Reproducibility & Transparent Failure-Mode Audit**: We release all `140` tasks, all three SFT slices, `400` closed-book evaluation records (`G0`–`G4`), `80` full `G4` interaction trajectories, SHA-256 provenance verification (`scripts/verify_provenance.py`), and an unvarnished analysis of where pure-model scaling hits clear boundaries.

<p align="center">
  <img src="../assets/figures/fig1_hero_ablation.svg" alt="Figure 1: Controlled Ablation Headline Results" width="100%" />
</p>

---

## 2. Related Work

Our experimental design and baselines synthesize findings across enterprise benchmarks, rule-guided reasoning, context internalization, and computer-use agent training:

| Paper & Venue / Org | Core Empirical Finding | Relevance to Lynx Cognition Bench |
| :--- | :--- | :--- |
| **[APEX-Accounting](https://arxiv.org/abs/2607.27189)** (Mercor × Ramp) | Across 160 private multi-step enterprise accounting tasks, the strongest of 9 frontier models reaches only `2.6%` `Pass^8`. | Underscores the gap between partial rubric scores and strict end-to-end reliability (note: `Pass^8` differs from our single-run `Strict Pass@1`). |
| **[RuleArena](https://arxiv.org/abs/2412.08972)** (ACL 2025) | LLMs suffer rule omission and arithmetic errors in real-world rule reasoning (baggage, NBA trades, taxes); external math/logic tools help. | Motivates separating rule-applicability reasoning from exact arithmetic verification during failure analysis. |
| **[IFScale](https://arxiv.org/abs/2507.11538)** (Distyl AI) | Under 500 concurrent keyword constraints, top models drop to ~`68%` instruction adherence with systematic omissions. | Motivates testing parameter internalization of coupled enterprise policies rather than relying solely on long prompts. |
| **[OPCD](https://arxiv.org/abs/2602.12275)** (Microsoft Research) & **[Experience Distillation](https://arxiv.org/abs/2607.21051)** | On-policy context distillation and experience distillation internalize interaction experience into model weights (retaining ≥`64.8%` of in-context gains vs `3.8%` for raw SFT, with `≥ 9.6×` higher sample efficiency than RL). | Directly backs distilling workplace experience into compact weights rather than relying on context alone or raw SFT. |
| **[ProCUA-SFT](https://arxiv.org/abs/2606.17321)** (NVIDIA) | Fine-tuning `UI-TARS 7B` directly on `22.5K` raw human trajectories drops OSWorld accuracy from `26.3%` to `8%–10%`; curated alignment raises it to `45.0%`. | Directly explains why raw-trajectory SFT (`G2`) collapses to `0%` Strict Pass@1 on long-horizon ERP tasks. |
| **[PC Agent](https://arxiv.org/abs/2412.17589)** & **[PC Agent-E](https://arxiv.org/abs/2505.13909)** (GAIR-NLP, ICLR 2026) | Lightweight desktop tracking (`PC Tracker`) + "Cognition Completion" turns `312` human trajectories into ~`141%` relative gain on WindowsAgentArena-V2. | Closest architectural precursor to Lynx's desktop-to-cognition pipeline; Lynx extends post-hoc completion (`D3`) with confirmed tacit-rule grounding (`D1`). |
| **[Reverse CoT Rationalization](https://arxiv.org/abs/2602.14469)** & **[CoT Unfaithfulness](https://arxiv.org/abs/2503.08679)** | Synthesizing CoT backward from known answers/actions triggers post-hoc rationalization and train-inference mismatch; even frontier CoTs exhibit implicit post-hoc rationalization in the wild. | Explains why frontier post-hoc CoT (`D3`) lags Lynx policy-grounded compilation (`D1`) by `2.67×` Strict Pass@1. |
| **[Agent S2](https://arxiv.org/abs/2504.00906)** (Simular) & **[GUI-360°](https://arxiv.org/abs/2511.04307)** (Microsoft Research) | Architectural decoupling of high-level planning / structured API execution from low-level pixel grounding eliminates monolithic interference. | Directly motivates evaluating tacit policy reasoning via 9 frozen structured ERP tools orthogonal to GUI pixel jitter. |
| **[OpenCUA](https://arxiv.org/abs/2508.09123)** (NeurIPS 2025) | Cross-OS desktop capture infrastructure and long-reasoning observation-thought-action supervision. | Informs structured compilation of desktop evidence into multi-turn reasoning trajectories. |
| **[Activity Frames](https://arxiv.org/abs/2608.05784)** & **[FOCAL](https://arxiv.org/abs/2604.19541)** | Zero-model deterministic screen/window segmentation (`86×` compression on a 51-day single-user log) and filtered on-device capture. | Informs deterministic edge-side segmentation and irrelevant-window exclusion during Stage-1 capture. |
| **[Agent KB](https://arxiv.org/abs/2507.06229)**, **[ACE](https://arxiv.org/abs/2510.04618)** (ICLR 2026) & **[COLLEAGUE.SKILL](https://arxiv.org/abs/2605.31264)** | Cross-task experience units, incremental playbook evolution, and dual-track role-to-skill distillation (stable capability mental models + versioned behavioral rules). | Motivates combining distilled weights with versioned rule tables and incremental revision in production (see also Silver & Sutton, *Welcome to the Era of Experience*, 2025). |

---

## 3. Benchmark & Controlled Data-Compilation Protocol

### 3.1 Domain 1 Task Suite Construction (`140` Tasks)

Domain 1 is built deterministically on [`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9) (`CC0-1.0`, pinned commit in [manifests/provenance.json](../manifests/provenance.json)):
- **74 Upstream Tasks**: Selected from `tasks_ui/` across 8 procurement and invoicing archetypes (not the remaining 226 unrelated upstream tasks).
- **66 Solver-Generated Extension Tasks (`2300`–`2365`)**: Generated from the same commit via `generate-tasks` (`seed=20261209`, `8` workers; verified `792/792` files byte-identical across independent re-runs).
- **Minimal Environment Adaptation**: `scripts/build_dataset.py` modifies only container-isolation paths (`1` connection branch in `setup_scenario.py`, `3` environment variables in `checks.py` for `ODOO_SETUP_SENTINEL` and `ODOO_VERIFIER_OUTPUT_DIR`). All business rules, formulas, and check weights remain byte-faithful to upstream.
- **Stratified Disjoint Splits**: `SHA-256(seed:task_id)` ranking within each archetype yields **60 Train** (with pinned smoke task `2000`) and **80 Eval** (`50` Easy, `30` Medium) tasks, comprising `817` public customer requests and `7,379` check definitions (`4,148` on the 80 eval tasks). Task IDs are disjoint and every SKU (`P<hex>-...`) and document reference (`r<hex>_...`) is uniquely salted per task; `16` synthetic customer display names recur across splits, measuring closed-book rule transfer to new task instances, numerical regimes, and salted entities.

### 3.2 Closed-Book Boundary, 9-Tool Action Space & Three-Tier Grading

- **Closed-Book Boundary**: At test time, models receive only `instruction_public.md` (customer names, item, quantities, deadlines, pre-tax budget caps), locked `anchor_date = 2026-12-11`, and three read-only Odoo parameters: `erp_bench.min_margin_percent`, `erp_bench.intake_bounds`, and `erp_bench.billing_tier` (opaque tier codes `TIER_NONE`, `TIER_IMM`, `TIER_NET30`, `TIER_DP_A`, `TIER_DP_B` concealing thresholds and down-payment percentages/amounts). Policy documents, reference plans, and graders are strictly withheld.
- **Frozen 9-Tool Contract**: Seven live Odoo JSON-2 RPC tools (`inspect_products`, `inspect_partners`, `list_documents`, `upsert_sales_orders`, `cancel_sales_orders`, `create_purchase_orders`, `create_customer_invoices`), one scratchpad (`save_worksheet`), and `finish_task`, under `MAX_STEPS = 25` and `temperature = 0.0`. Using structured RPC tools intentionally decouples enterprise policy reasoning from browser pixel-localization noise.
- **Three Terminal-State Metrics** (excluding `NA` checks):
  1. **Tacit Policy Pass Rate (Pooled)**: `PASS` fraction pooled across all applicable checks belonging to the 12 tacit enterprise policy groups (`2,583`–`2,878` applicable checks per group).
  2. **Sub-check Rubric Score**: Equal-weighted mean across the 80 eval tasks of each task's pass rate over all applicable checks.
  3. **Strict End-to-End Pass@1**: `1` iff **100%** of applicable checks pass in the live PostgreSQL database after episode completion.

### 3.3 One-Source, Three-Slice Compilation (`D1` / `D2` / `D3`)

Stage 1 captures 60 isolated macOS desktop demonstrations (Chrome Odoo 19 + local `calc.csv`) via `lynx-edge` and `lynx-capture`, verified across `42,254` nanosecond temporal evidence checks (`future_context = 0`, `outcome_after_end = 0`) with `152` retrospective policy confirmations (`provenance: "retrospective_confirmation"`). Stage 2 compiles those 60 episodes into `1,162` canonical tool-calling turns (`1,102` business actions + `60` `finish_task`) verified `60/60` (`3,086/3,086` checks) via live Odoo 19 replay, then derives three strictly trajectory-locked SFT slices:

$$\operatorname{strip\_reasoning}(D_1) \equiv D_2 \equiv \operatorname{strip\_reasoning}(D_3)$$

<p align="center">
  <img src="../assets/figures/fig2_same_trajectory_mechanism.svg" alt="Figure 2: Controlled One-Source Three-Slice Compilation Mechanism" width="100%" />
</p>

- **`D2` (`Raw Action`, `0/1,162` thoughts)**: Silent `</think>` directly into tool calls; `0.00%` (`0/481`) static explicit policy coverage.
- **`D3` (`Step-wise Causal Post-hoc CoT`, `1,102` thoughts)**: Frontier model `codex/gpt-6.2-sol` sees public brief, prior observations `0..t-1`, and step-`t` action (masked from step-`t` outcome and `> t` steps); `14.35%` (`69/481`) static policy coverage and **`0/16`** down-payment threshold coverage.
- **`D1` (`Lynx Policy-Grounded`, `1,102` thoughts)**: `287` reused read-only exploration thoughts + `815` policy-grounded decision thoughts compiled with four constraints: (i) public-cue `applicable_rules` bank selected strictly by test-visible runtime parameters, (ii) causal `observed_facts` + `sanitized_worksheet_csv` + `Decimal` (`ROUND_HALF_UP`) arithmetic facts, (iii) fine-grained `action_subkind` disambiguation, and (iv) `8,192`-token sliding-window visibility audit verified across all `122` cross-window turns (`0` violations). Static policy coverage reaches `43.87%` (`211/481`) and **`16/16`** down-payment threshold coverage; all three slices pass `0/1,162` violations on implemented causal-leakage checks.

---

## 4. Experimental Setup, Training Ledger & Cost Accounting

### 4.1 Model, LoRA Topology & Token-Level `<think>` Alignment

All fine-tuned models (`G2`, `G3`, `G4`) share the exact same base model (`Qwen/Qwen3.5-9B`, `Apache-2.0`, 32 layers = 24 Gated DeltaNet `linear_attn` + 8 `self_attn`, vocab `248,320`) and training configuration: unquantized `BF16` mixed precision (`load_in_4bit = False`), PEFT LoRA (`r = 32`, `alpha = 64`, `dropout = 0.05`, `bias = "none"`) attached to all **`248`** language linear projection layers (`86,556,672` trainable parameters, `346.30 MB` FP32 `safetensors`), `adamw_torch`, `lr = 1e-4`, cosine schedule with `5%` warmup, effective batch size `16` (`4 × 4`), `5` epochs, `seed = 42`, `max_seq_len = 8192`, `split_overflow_turns = True` (`1,162/1,162` turns retained with `0` truncation), `packing = False`, and `Liger-Kernel` fused linear cross-entropy.

Because Qwen3.5's assistant prefill `<|im_start|>assistant\n<think>\n` encodes to `[248045, 74455, 198, 248068, 198]` whereas generic empty-thought templates merge `\n\n` into token `271`, training and `vLLM 0.35.0` inference share a unified template (`training/qwen35_chat_template.jinja`) masking the 5-token prefix and all history with `label = -100`.

### 4.2 Measured Training Ledger & End-to-End Cost (~$30)

| Metric | **G2 (`D2` Raw Traj)** | **G3 (`D3` Post-hoc CoT)** | **G4 (`D1` Lynx Data)** |
| :--- | ---: | ---: | ---: |
| Training GPU | NVIDIA H100 NVL | NVIDIA H100 NVL | NVIDIA A100-SXM4-80GB |
| Encoded Windowed Samples (Overflow Conv.) | 103 (15) | 141 (33) | 164 (42) |
| Supervised Loss Tokens | 165,340 | 219,713 | **233,401** (`+6.23%` vs D3) |
| Micro-Steps / Optimizer Steps (5 Epochs) | 130 / **35** | 180 / **45** | 205 / **55** (`+22.22%` vs D3) |
| Final Average Training Loss | `0.185073` | `0.287307` | `0.248804` |
| Peak Allocated VRAM | 41.72 GiB | 41.73 GiB | 42.24 GiB |
| Wall-Clock Training Time | 26.72 min (`0.45 h`) | 37.38 min (`0.62 h`) | **67.11 min (`1.12 h`)** |
| LoRA Adapter Artifact Size | 346.30 MB | 346.30 MB | 346.30 MB |

- **End-to-End Build Cost (`~$30`)**: Combining single-GPU BF16 LoRA training (`1.12` A100 GPU-hours, typically `$1.7`–`$4.5` at cloud spot/on-demand rates) with LLM compilation/verification calls across the 60 demonstrations brings the full end-to-end build cost to **approximately `$30`**.
- **Inference Footprint (`G4`, 80 Closed-Book Tasks on 1× NVIDIA L40 48GB)**: `1,457` tool calls, `8,240,952` cumulative prompt tokens (`103,012`/task), `310,398` completion tokens (`3,880`/task), `1.98` hours wall-clock including PostgreSQL template cloning and live Odoo RPC execution.
- **Pre-Evaluation Gates**: Every checkpoint passed Gate 1 (static causal/rule audit), Gate 2 (offline `<think>` + tool-call parse probe), and Gate 3 (online `vLLM` serving + `adapter_model.safetensors` SHA-256 verification). All 5 groups completed `80/80` episodes with `0` unresolved infrastructure errors.

---

## 5. Main Results & Statistical Significance

### 5.1 Overall Leaderboard (`n = 80` Held-Out Closed-Book Tasks)

| Group | Model & Supervision (Same 60 Trajectories) | Tacit Policy | Rubric | Easy (`50`) | Medium (`30`) | Strict Pass@1 | DP (`DP_A` / `DP_B`) | Avg Steps | Step-Limit (`25`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **G4** | `Qwen3.5-9B` + **D1 Lynx Policy-Grounded** | **82.18%** (`2,365/2,878`) | **83.91%** | **91.72%** | 70.90% | **20.00%** (`16/80`) | **17/56** (`0/28` / `17/28`) | 18.21 | 9 |
| **G3** | `Qwen3.5-9B` + **D3 Frontier Post-hoc CoT** | 76.89% (`2,159/2,808`) | 79.62% | 85.02% | 70.61% | 7.50% (`6/80`) | 0/56 (`0/28` / `0/28`) | 19.14 | 15 |
| **G2** | `Qwen3.5-9B` + **D2 Raw Action SFT** | 62.32% (`1,659/2,662`) | 66.16% | 72.13% | 56.21% | 0.00% (`0/80`) | 0/56 (`0/28` / `0/28`) | 17.81 | 19 |
| **G0** | `Qwen3.5-9B` Zero-Shot Base | 53.54% (`1,383/2,583`) | 62.38% | 61.57% | 63.73% | 2.50% (`2/80`) | 0/56 (`0/28` / `0/28`) | 16.10 | 6 |
| **G1** | `codex/gpt-6.2-sol` Zero-Shot (Frontier Ref) | 64.69% (`1,764/2,727`) | 72.36% | 59.91% | **93.12%** | **40.00%** (`32/80`) | 0/56 (`0/28` / `0/28`) | **7.94** | **0** |

### 5.2 Paired Task-Cluster Bootstrap & Exact Hypothesis Tests (`10,000` Replicates, `seed = 42`)

| Comparison | Tacit Pooled $\Delta$ (pp, 95% CI) | Task Sign Test (`+ / - / tie`, $p$) | Rubric $\Delta$ (pp, 95% CI) | Strict Pass@1 $\Delta$ (pp, 95% CI) | Exact McNemar (`+ / -`, $p$) |
| :--- | ---: | :--- | ---: | ---: | :--- |
| **G4 vs G3** (Policy distillation gain) | **`+5.29`** `[+0.95, +9.75]` | **50 / 19 / 11** (`p = 0.000244`) | `+4.30` `[-0.13, +8.85]` | **`+12.50`** `[+3.75, +21.25]` | **+12 / -2** (`p = 0.01294`) |
| **G4 vs G2** (vs Raw trajectories) | **`+19.85`** `[+14.50, +25.40]` | **64 / 12 / 4** (`p = 1.00e-9`) | **`+17.76`** `[+12.73, +22.97]` | **`+20.00`** `[+11.25, +28.75]` | **+16 / -0** (`p = 3.05e-5`) |
| **G4 vs G0** (vs Zero-shot 9B) | **`+28.63`** `[+22.56, +34.55]` | **66 / 10 / 4** (`p = 2.96e-11`) | **`+21.54`** `[+15.40, +27.59]` | **`+17.50`** `[+8.75, +26.25]` | **+15 / -1** (`p = 0.000519`) |
| **G4 vs G1** (vs Frontier zero-shot) | **`+17.49`** `[+7.18, +27.37]` | 39 / 33 / 8 (`p = 0.556`) | **`+11.55`** `[+2.00, +21.13]` | `-20.00` `[-33.75, -6.25]` | +10 / -26 (`p = 0.01133`) |
| **G3 vs G2** (Post-hoc vs Raw) | **`+14.57`** `[+8.52, +20.57]` | **60 / 12 / 8** (`p = 8.06e-9`) | **`+13.46`** `[+8.51, +18.49]` | **`+7.50`** `[+2.50, +13.75]` | **+6 / -0** (`p = 0.03125`) |

<p align="center">
  <img src="../assets/figures/fig4_bootstrap_and_winloss.svg" alt="Figure 4: Paired Bootstrap Forest Plot and Head-to-Head Win Loss" width="100%" />
</p>

### 5.3 Denominator Robustness & Non-Down-Payment Generalization

1. **Denominator Sensitivity (`G4 vs G3`)**: Because model actions determine whether downstream checks become applicable (`2,878` vs `2,808`), we verify three estimators: pooled tacit checks (**`+5.29 pp`**), equal-weighted per-task mean (**`+5.31 pp`**, 95% CI `[+0.74, +9.88]`), and shared-applicable checks only (`n = 2,773`, **`+5.37 pp`**; `G4` exclusively passes `379` vs `G3` `230`).
2. **Excluding All 20 Down-Payment Tasks (`n = 60` Remaining Tasks)**: `G4` retains clear gains across non-down-payment tasks: Tacit `82.93%` vs `77.73%` (**`+5.20 pp`**), Rubric `83.40%` vs `79.45%` (**`+3.95 pp`**), and Strict Pass@1 `25.00%` (`15/60`) vs `10.00%` (`6/60`, **`2.50×`**), confirming that the advantage is not confined to a single down-payment rule.

---

## 6. Policy-Level, Archetype & Failure-Mode Analysis

### 6.1 12 Enterprise Tacit Policy Groups

<p align="center">
  <img src="../assets/figures/fig3_policy_heatmap.svg" alt="Figure 3: 12 Enterprise Tacit Policy Groups Compliance Matrix" width="100%" />
</p>

Key mechanistic insights from the 12-policy matrix:
- **Joint interpretation of Margin, Stock, and PO Consolidation**: `G0`'s apparent `87.50%` margin pass rate occurs largely because it rarely issues new POs (only `42.50%` stock coverage and `6` applicable PO consolidation checks). By contrast, `G4` raises stock/supply coverage to **`96.25%`** (`77/80`) and PO consolidation to **`96.92%`** (`63/65`) while improving new-spend margin compliance from `65.00%` (`G3`) to **`75.00%`** (`60/80`).
- **PO Source Traceability**: Absolute passes rise from `44` (`G3`) to `51` (`G4`), while the expanded applicable denominator (`52 → 66`) yields a `-7.34 pp` rate shift.

### 6.2 Per-Archetype Breakdown & Loss vs. Generalization

<p align="center">
  <img src="../assets/figures/fig5_archetypes_and_efficiency.svg" alt="Figure 5: Per-Archetype Breakdown and Supervision Density vs Generalization" width="100%" />
</p>

- **Easy vs. Medium Stratification (`G3 → G4`)**: Gains concentrate heavily on the 50 Easy tasks (`Tacit 81.01% → 88.42%`, `+7.41 pp`; `Rubric 85.02% → 91.72%`, `+6.70 pp`; `Strict 5/50 → 13/50`), reaching **`99.03%`** Rubric on `26_net_30`. On the 30 Medium tasks, `06_mixed_seeded` surges `+17.70 pp` (`63.08% → 80.78%`) and `05_all_seeded` improves Strict (`0 → 3`), offset by regression on `07_mixed_seeded_invoicing` (`-15.07 pp`), yielding `Medium` parity (`Rubric 70.61% → 70.90%`, `Strict 1/30 → 3/30`).
- **Training Loss Does Not Predict Policy Transfer**: `G2` (`D2` Raw Action) reaches the lowest average training loss (`0.1851`) yet scores `0.00%` (`0/80`) Strict Pass@1, demonstrating that memorizing action syntax without explicit decision rationales fails to transfer under closed-book shifts.

### 6.3 Four Observed Failure Modes of a Pure 9B Model (`G4`)

Auditing all `80` full interaction logs (`reports/eval-causal-d1v2-s42/interactions/G4_s42/`) identifies four systematic limitations:
1. **Opaque Fixed Constants (`TIER_DP_A`: `0/28` vs `TIER_DP_B`: `17/28`)**: Under `TIER_DP_A` (`>= $6,000 → fixed $250`), `G4` correctly recognized down-payment triggering but substituted `40%` (`14×`), `20%` (`5×`), `$200` (`4×`), or `$500` (`3×`), never hitting `$250`. Arbitrary fixed monetary constants should be supplied via versioned policy lookup tables rather than memorized solely in 9B weights.
2. **Neural Arithmetic Errors (`20` Margin Failures)**: `11` tasks fell below the new-spend margin floor (e.g., `Task 2008`: true margin `24.49% < 28.80%`, miscalculated in `<think>` as `24.07%` and mistakenly accepted) and `9` lacked matching valid sales revenue. Deterministic `Decimal` validation guards are required for financial inequalities.
3. **4-Stage Horizon Omission (`Medium 07`)**: In the longest four-stage workflow (screen drafts → confirm/cancel → consolidate POs → invoice retained orders), `G4` omitted `create_customer_invoices` on `7/10` tasks, motivating explicit stage-completion checklists.
4. **Business Tool Error Recovery (`0/5` Strict on Error Episodes)**: Across `G4`'s 80 runs, `19` business-level tool errors occurred (`13` in `cancel_sales_orders`, `6` in `upsert_sales_orders`) across `5` tasks, none of which recovered to Strict Pass (`0/5`).

### 6.4 Discussion: Context/Skills vs. Weight Distillation & Raw-Trajectory Degradation

Two broader empirical lessons connect our results directly to recent agent-training literature:
- **Why Context / Skills Alone Are Insufficient for Dense Tacit Policies**: Beyond the extraction bottleneck (hidden rules in partner `Internal Notes` and undocumented team conventions rarely exist as complete Skills), **[IFScale](https://arxiv.org/abs/2507.11538)** demonstrates that even frontier models drop to ~`68%` constraint adherence at 500 concurrent instructions, and **[RuleArena](https://arxiv.org/abs/2412.08972)** documents persistent rule-omission and arithmetic errors even when rules are provided verbatim in context. In line with **[OPCD](https://arxiv.org/abs/2602.12275)**, **[ACE](https://arxiv.org/abs/2510.04618)**, and **[Agent KB](https://arxiv.org/abs/2507.06229)**, our findings support a layered design: internalizing stable multi-step decision habits into weights while externalizing volatile numeric constants (like `TIER_DP_A` `$250`) into versioned lookup tables and exact math into deterministic `Decimal` verifiers.
- **Why Raw-Trajectory SFT Degrades End-to-End Reliability**: Our observation that `G2` (`D2` Raw Action) drops Strict Pass@1 below the zero-shot 9B base (`0/80` vs `2/80`, stalling `19/80` times despite the lowest training loss `0.1851`) directly mirrors **[ProCUA-SFT](https://arxiv.org/abs/2606.17321)** (NVIDIA), where raw human trajectory fine-tuning on `UI-TARS 7B` degraded OSWorld accuracy from `26.3%` to `8%–10%` before causal alignment lifted it to `45.0%`. Together with **[PC Agent-E](https://arxiv.org/abs/2505.13909)** and **[OpenCUA](https://arxiv.org/abs/2508.09123)**, this establishes that supervision quality — not raw trajectory volume — governs policy generalization.
- **Why Frontier Scaling Alone Does Not Close the Enterprise Know-How Gap**: Consistent with **[APEX-Accounting](https://arxiv.org/abs/2607.27189)** (`2.6%` `Pass^8` across 9 frontier models on 160 private accounting workflows), our zero-shot frontier baseline `G1` scores `93.12%` on explicit `Medium` screening yet only `64.69%` on tacit enterprise policies (`0/56` on conditional down payments), confirming that organizational know-how must be explicitly compiled rather than assumed to exist in public pretraining corpora.

---

## 7. Threats to Validity & Future Work

- **Optimizer Step & Token Budget Confounding**: Under fixed `5` epochs and zero-truncation windowing, `G4` trained for `55` optimizer steps (`233,401` supervised tokens on A100) vs `G3`'s `45` steps (`219,713` tokens on H100 NVL). While explicit down-payment rule coverage (`16/16` vs `0/16`) and closed-book `DP_B` transfer (`17/28` vs `0/28`) strongly support content attribution, fixed-step and equal-token ablations remain necessary to fully isolate budget effects.
- **Single Seed & Multiple Comparisons**: Reported 95% CIs capture task-level sampling variance at `seed = 42` without multiplicity adjustment; multi-seed (`seed = 43, 44`) and cross-architecture/scale replications are planned.
- **Confirmed Policy Input Scope**: `D1` relies on `152` retrospective confirmations plus explicit procurement constraints; it does not claim zero-human discovery of hidden policies from unannotated screen recordings.
- **Hardware Topology & Two Resumed Tasks**: `G4` served on `L40` while `G0/G2/G3` served on `L20`; two interrupted `G4` tasks (`2044`, `2347`, both lacking initial grader output) were resumed idempotently and both ended in `tool_step_limit` (`Strict Fail`; excluding both leaves `G4 vs G3` Tacit at `82.18% vs 77.14%`). We compare only terminal-state grading, not cross-GPU latency.
- **Future Directions**: (1) Multi-seed (`43, 44`) and fixed-step ablations; (2) separate hybrid-runtime track combining distilled weights with lookup tables, `Decimal` guards, and stage checklists; (3) expanding Lynx Cognition Bench to additional enterprise domains beyond ERP.

---

## Appendix A: Reproducibility Manifest & Third-Party Licenses

All pinned revisions, dataset checksums, and evaluation records are maintained in the machine-readable manifest [manifests/provenance.json](../manifests/provenance.json) and can be verified in one command via `python3 -B scripts/verify_provenance.py`. Full third-party license notices are in [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md).

| Asset | Path / Source | Key Specification |
| :--- | :--- | :--- |
| Upstream Tasks | [`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9) (`CC0-1.0`) | 74 upstream UI tasks + 66 solver-generated (`seed=20261209`) = 140 tasks |
| Runtime Environment | `odoo:19.0-20261203` + `postgres:18.7` | Frozen 9-tool JSON-2 RPC contract, `MAX_STEPS = 25`, `temp = 0.0` |
| Base Model | [`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B) (`Apache-2.0`) | 32 layers, `248` linear LoRA modules (`86.56M` trainable params, `346 MB`) |
| SFT Datasets (`D1/D2/D3`) | `datasets/d{1,2,3}_*.jsonl` | Same `60` demos (`1,162` byte-identical turns), differing only in `<think>` supervision |
| Trained LoRA Weights (`G4/G3/G2`) | 🤗 [`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora) | `G4_s42` at root, `controls/G3_s42` & `controls/G2_s42` (`seed = 42`, `35 / 45 / 55` steps; `loss = 0.185 / 0.287 / 0.249`) |
