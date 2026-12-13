# Lynx Cognition Bench

**面向真实工作现场的 Know-how 蒸馏与模型能力评测基准**  
*仅用 **60 条** **Lynx Cognition 引擎**编译出的真实工作经验数据（端到端成本约 `$30`），让 **9B 开源模型（`Qwen3.5-9B`，`346 MB` LoRA）** 在真实 ERP 闭卷评测中：**隐性业务 Know-how反超 ~1T\* 级前沿模型 `GPT-6.2-sol` `+17.5 pp`**、**核心规则密集业务严格一次通关率反超近 `2 倍`**、**较同轨迹事后 CoT 提升 `2.67 倍`**、**较未微调底座跃升 `8 倍`**。*

[![License: MIT](https://img.shields.io/badge/Code%20License-MIT-blue.svg)](LICENSE)
[![Domain 1 Tasks: CC0-1.0](https://img.shields.io/badge/Domain%201%20Tasks-CC0--1.0-green.svg)](docs/UPSTREAM-ERP-BENCH-LICENSE)
[![Hugging Face Weights](https://img.shields.io/badge/Weights-Hugging%20Face-FFD21E?logo=huggingface&logoColor=000)](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora)

> 🌐 **语言切换**：[English](README.md) | **简体中文** · 🤗 **开源权重**：[`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora) · 📄 **学术技术报告**：[中文学术技术报告](docs/TECHNICAL-REPORT.zh-CN.md) | [English Report](docs/TECHNICAL-REPORT.md) | [评测协议说明](docs/METHODOLOGY.md)

![Lynx Cognition Bench v1 核心受控消融结果](assets/figures/zh-CN/fig1_hero_ablation.svg)

### 30 秒看懂这组实验最反直觉的四个数字

- **以小博大：9B 开源模型（60 条数据 · `~$30`）正面反超 ~1T\* 级前沿模型 `GPT-6.2-sol`** — 据互联网公开估算，GPT-6 系列总参数量在 `~1T` 级别（*注：`~1T` 信息来源于互联网估算，官方未公布精确参数量，可能不准确，仅供参考*），参数规模约高出 9B 两个数量级。仅注入 **60 条** Lynx 蒸馏数据后，`Qwen3.5-9B`（`346 MB` LoRA）在 80 题全量评测中：**隐性业务 Know-how 遵循率 `82.2%` vs `64.7%`（领先 `+17.5 pp`）**、**业务分项总分 `83.9%` vs `72.4%`（领先 `+11.6 pp`）**；在占全题库 62.5% 的 50 道规则密集型核心业务题（`Easy`）上，更是以 **`91.7%` vs `59.9%`（`+31.8 pp`）** 与 **`26.0%` vs `14.0%` 严苛一次通关率（近 `2 倍`）** 全面超越 `GPT-6.2-sol`。
- **同源 60 案严格对照：纯操作轨迹越训越差（**`0/80`**），Lynx 经验编译直接拉出** `8 倍` **/** `2.67 倍` **断层** — 锁定完全相同的 60 条示范与逐字节一致的 1,162 步动作：纯动作模仿（`D2`）尽管训练 Loss 最低（`0.185`），闭卷严格通关率却**暴跌至** `0.0%`**（**`0/80`**）**，甚至低于不微调的 9B 底座（`2/80`）；前沿教师事后补写 CoT（`D3`）仅达 `6/80`（`7.5%`）；Lynx 经验编译（`D1`）一举跃升至 `16/80`**（**`20.0%`**，底座的** `8 倍`**、事后 CoT 的** `2.67 倍`**，**`p = 0.013`**）**，逐题 `50 胜 19 负`**（**`p = 0.00024`**）**，超步卡死数腰斩（`-53%`）。
- **隐藏商业阈值唯一破零者：**`0/56` **vs** `17/28` — 在企业隐藏的分档预付款政策上，`GPT-6.2-sol`、9B 底座、纯轨迹 SFT、前沿事后 CoT **四组全部** `0/56` **归零**；唯有 Lynx 蒸馏 9B 学会了 `$2,000 → 40%` 隐藏分叉规则，闭卷突破至 `17/28`**（**`60.7%`**）**。
- **数量级级别的成本差**：无需数万条标注、无需百卡集群——`60` **条真实示范 + 单张 A100** `67` **分钟 + 约** `$30` **总成本**，产出的 `346 MB` 轻量 LoRA 适配器在**单张 48GB GPU** 即可私有化推理，数据质量直接击穿参数规模壁垒。

---

## 为什么轨迹不等于经验（`Trajectory ≠ Experience`）

大模型走向真实工作世界后，决定模型能力上限的瓶颈正在从算力转向**专业训练数据的生产范式**：

| 演进阶段 | 数据范式 | 主流供给方式 | 能力天花板 |
| :--- | :--- | :--- | :--- |
| **数据 1.0** | **数据标注** | 清洗、分类、人工打标 | 依赖人力规模，无法承载复杂专业推理 |
| **数据 2.0** | **专项数据生产** | 合成蒸馏、独立专家构造、静态历史记录 | 易被模型厂内化；受限于专家工时；缺失动态业务状态与隐性判断依据 |
| **数据 3.0** | **工作经验编译** | 深入真实跨软件工作现场，持续编译动态状态、专业判断与可校验结果 | 需要系统级持续理解与上下文基础设施（`Context Infra`） |

当前行业内常见的智能体训练数据，大多只截断了完整工作的局部切片：

- **专业决策链（Reasoning / Decision）**：模型学会了纸面推演，*却未必能在真实软件里落地执行*；
- **纯操作轨迹（Computer Use / 录屏动作）**：模型学会了点击与调接口，*却看不懂动作背后的业务规则与隐性门槛*；
- **工具调用日志（Research / Tool Use）**：模型学会了查信息，*却难以在长链路中把一件专业的事端到端做对*。

模型真正稀缺的，是具备 **真（真实业务机制）、长（复杂长程任务）、专（专业判断与约束）、动（状态持续演进）、验（结果与过程可校验）** 五维特征的完整专业经验——贯通 `任务背景 → 调查取证 → 专业判断 → 跨系统执行 → 动态调整 → 结果验证` 全链路。

---

## Lynx Cognition 引擎：持续理解并编译真实工作

把正在发生的真实工作持续转化为模型可学习的资产，不是简单的“数据采集”，而是一项环环相扣的系统工程（`Data Infra ≠ Context Infra`）：抓下屏幕不等于理解现场，拼凑日志不等于还原跨软件任务，存下历史不等于掌握当前有效状态，录下操作更不等于拿到可复用的专业 Know-how。

本仓库评测的高质量经验数据由 **Lynx Cognition 蒸馏引擎** 编译产出，底层运行于轻量自主计算底座 **[Open Compute](https://open-compute.dev)** 之上：

![Lynx Cognition 蒸馏引擎与完整专业工作经验闭环](assets/figures/zh-CN/fig0_lynx_engine.svg)

- **Context Engine（原生异构拓扑融合引擎）**：统一屏幕帧、原生键鼠输入、本地文件与业务系统信号，自动还原跨软件业务对象与任务边界。
- **Dynamic Cognition（持续动态认知引擎）**：低资源占用下持续感知，处理中断、修改、撤回与多任务交织，始终维护真实有效的动态任务状态。
- **Experience Compiler（任务状态转移与经验编译引擎）**：将动作前可见条件、经确认的企业隐性规则、确定性算术核算、执行动作与真实系统反馈绑定，统一编译为可学习的 **SFT / RL 专业经验数据集**、**可复位交互任务环境** 与 **确定性终态评分器**。
- **Open Compute**（[`open-compute.dev`](https://open-compute.dev) · [`github.com/elliothux/open-compute`](https://github.com/elliothux/open-compute)）：轻量自主计算底座——向下支撑企业私有化低开销运行，向上承载任务复位、真实回放与多实例并发评测。

### 理论基础

Lynx Cognition 引擎的设计建立在两项与“工作现场经验蒸馏”高度同源的前沿研究基础之上：

- **少量示范 + 认知补全（[PC Agent-E](https://arxiv.org/abs/2505.13909)，ICLR 2026，上海交通大学 GAIR Lab；前作 [PC Agent](https://arxiv.org/abs/2412.17589)）**：证明通过轻量桌面采集与“认知补全（Cognition Completion）”还原人类动作背后的决策推理，仅用 `312` 条人类示范即可在 WindowsAgentArena-V2 实现 **`+141%`** 相对提升。Lynx Cognition 在此基础上把“事后猜测意图（`D3`）”进一步推进为**经确认的企业隐性业务 Know-how 与确定性算术锚定（`D1`）**，在企业长链路任务上实现进一步跨越。
- **经验蒸馏进权重（[Sample-Efficient Learning from Agent Experience](https://arxiv.org/abs/2607.21051)，ByteDance Seed × Monash；另见微软研究院 [OPCD](https://arxiv.org/abs/2602.12275)）**：提出并系统验证 **Experience Distillation（经验蒸馏）**——将结构化交互经验直接内化进模型权重，可在移除外部上下文后仍保留 **≥ `64.8%`** 的上下文学习增益，而**直接对原始轨迹做 SFT 仅恢复 `3.8%`**，同时样本效率较经典强化学习高出 **`≥ 9.6 倍`**。

与 David Silver 和 Richard S. Sutton 在 ***Welcome to the Era of Experience***（2025）中提出的“经验时代”范式一致，这两项研究共同奠定了 Lynx Cognition 的核心命题：**把经过验证的工作现场决策经验直接蒸馏进轻量模型权重，比堆砌裸操作轨迹或纯上下文注入高效一个数量级以上。**

---

## 同源轨迹受控评测：数据质量如何决定模型上限

要检验“工作经验编译”究竟能带来多大增益，最有说服力的方式不是堆砌样本量，而是把其他变量全部锁死。

在 **Lynx Cognition Bench** 中，三组微调实验锁定**完全相同的 60 条真实工作示范**、**逐字节一致的 1,162 步工具动作与真实 Odoo 19 返回**（`strip_reasoning(D1) == D2 == strip_reasoning(D3)`），以及**同一个 9B 开源模型（**`Qwen/Qwen3.5-9B`**）**——唯一改变的，只有动作前编译出的训练监督信号：

![同源 60 案三切片 Know-how 蒸馏机制与结果对比](assets/figures/zh-CN/fig2_same_trajectory_mechanism.svg)

### 核心实测表现（`v1` · Domain 1：80 道闭卷真机 Odoo 19 独立测试题）

| 受控对比（80 道闭卷真机独立测试题）                | 实测表现                                                | 核心发现                                                                                                                                                                                                                                          |
| :--------------------------------- | :-------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **对比纯操作轨迹微调（**`G2 / D2`**）**       | 严格一次通关 `0% → 20.0%`（隐性业务 Know-how 遵循 `+19.9 pp`）                | 纯动作模仿尽管训练 Loss 最低（`0.185`），闭卷端到端通关率却直接归零（`0/80`）。                                                                                                                                                                                             |
| **对比前沿模型事后 CoT 蒸馏（**`G3 / D3`**）** | 严格一次通关 `2.67 倍`（`16/80` vs `6/80`，`p = 0.013`）      | 前沿教师事后看日志补写推理，仍猜不透企业隐藏阈值（预付款 `0/56`）；Lynx 再涨 `+5.3 pp`（逐题 `50 胜 / 19 负`，`p = 0.00024`）。                                                                                                                                                       |
| **对比未微调 9B 零样本底座（**`G0`**）**       | 严格通关 `8 倍`（`2/80 → 16/80`）· 隐性 Know-how `+28.6 pp`           | 仅需 **60 条**经过验证的现场工作示范，即可把通用 9B 底座转化为高合规垂类专家模型（`53.5% → 82.2%`）。                                                                                                                                                                              |
| **对比 ~1T\* 级前沿模型零样本（`G1`）**        | 隐性 Know-how `+17.5 pp` · 总分 `+11.6 pp` · Easy 严格通关 `1.86×` | 9B + 60 条 Lynx 数据（`346 MB` LoRA）在全局隐性 Know-how（`82.2%` vs `64.7%`）、总分（`83.9%` vs `72.4%`）及 50 道核心规则密集题（Rubric `91.7%` vs `59.9%`、Strict `26.0%` vs `14.0%`）上全面反超互联网估算 `~1T` 级规模的 `codex/gpt-6.2-sol`（*注：`~1T` 为互联网非官方估算，可能不准确*；后者凭通用规划优势在 30 道显式 `Medium` 题领先，全局 Strict 为 `40.0%`）。 |
| **隐藏阈值规则迁移（**`TIER_DP_B`**）**      | `0/28 → 17/28`（`60.7%`）                             | 其余 4 组基线（`G0 / G1 / G2 / G3`）全部为 `0/28`，唯有 Lynx 经验编译数据学会了 `$2,000 → 40%` 隐藏分叉规则。                                                                                                                                                              |
| **端到端构建成本**                        | 仅约 `$30` **美元 · 单卡 · 67 分钟**                        | 60 案数据编译 + 单张 A100 跑 `67` 分钟 BF16 LoRA；最终适配器仅 **346 MB**，**单张 48GB GPU** 即可私有化部署。                                                                                                                                                             |

### 一道真实考题的切片对比（`Task 2025`：同题两张单，动作完全相反）

在 `Task 2025` 中，企业隐性开票政策（`TIER_DP_B`）规定：未税总额 `>= $2,000` 先开 `40%` **预付款发票**再开余额票；`< $2,000` 直接开**单张常规发票**。

- **前沿模型事后 CoT（**`D3`**）**（只复述动作，遗漏隐藏门槛）：
  > _“I'll post a regular invoice for Terra Media's confirmed order S00002, following the worksheet's billing plan.”_ → **面对全新金额组合无法泛化（闭卷评测** `0/28`**）。**
- **Lynx 经验编译引擎（**`D1`**）**（将当下可见事实与确认规则精准绑定）：
  > _“Under TIER_DP_B, Terra Media's confirmed order S00002 totals $1,212.60 pre-tax, below the $2,000.00 threshold. I'll create and post one regular invoice with 30 Days terms and taxes cleared.”_ → **闭卷泛化至全新订单（**`17/28`**，**`60.7%`**）。**

---

## 实测拆解（`v1` · Domain 1：企业 ERP）

> **多行业演进**：企业 ERP 采购协同与财务开票（`60` 训练 / `80` 测试）是本基准的 `v1` **首个垂类场景（Domain 1）**。依托可复用的 Experience Compiler 与 Open Compute 底座，后续版本将持续扩展至制造业非标核价、财税对账、跨境贸易与物流、供应链履约等跨系统、强判断、结果可验证的行业场景。

### 1. 全部 12 类企业隐性业务 Know-how 掌握度热力矩阵

相对前沿教师事后 CoT（`G3`），Lynx 数据在 **12 类隐性业务规则中的 10 类实现净提升**——同供应商单 PO 合并 `+20.5 pp`、在库现货与供应覆盖 `+15.0 pp`、发票与预付款金额 `+14.2 pp`、供应商产能上限与起订量 `+13.8 pp`：

![12 类企业隐性业务 Know-how 掌握度热力矩阵](assets/figures/zh-CN/fig3_policy_heatmap.svg)

### 2. 统计显著性与运行稳定性（10,000 次配对 Bootstrap）

在 80 道配对测试题上，Lynx 数据逐题胜负为 `66 胜 10 负`（vs 9B 底座）、`64 胜 12 负`（vs 纯操作轨迹）、`50 胜 19 负`（vs 事后 CoT，`p = 0.00024`），并将 25 步耗尽卡死率降低 `53%`（`19 → 9` 题）：

![10,000 次配对 Bootstrap 置信区间与逐题胜负分析](assets/figures/zh-CN/fig4_bootstrap_and_winloss.svg)

### 3. 8 类业务原型表现 & 为什么“训练 Loss 更低”反而可能泛化更差

纯操作轨迹微调（`G2`）取得了**最低的平均训练 Loss（**`0.1851`**）**，但闭卷严苛通关率却是 `0.0%`**（**`0/80`**）**——死记硬背工具格式无法迁移到隐性规则判断。当训练数据的显式业务 Know-how 覆盖率从 `0% → 14.3% → 43.9%` 提升时，Easy 50 题分项得分冲上 `91.7%`（`Net-30` 账期闭环达 `99.0%`）：

![8 类业务原型细分表现与训练 Loss/规则密度对比](assets/figures/zh-CN/fig5_archetypes_and_efficiency.svg)

### 4. 主榜总表（80 道闭卷真机测试题：50 Easy + 30 Medium）

五组实验均运行于完全一致的预烘焙 PostgreSQL 18.7 / Odoo 19.0 模板库（`anchor_date = 2026-12-11`）、同一 9 工具接口规范、`temperature = 0.0`、`MAX_STEPS = 25`、`Pass@1`，全部 `400` 局评测 **0 未解决基础设施故障**。

| 组别 | 训练数据方案 / 基线（同源 60 案，`1,162` 步） | 隐性业务 Know-how 遵循率 | 业务分项总分 | Easy (`50`) | Medium (`30`) | 端到端一次通关 | 预付款合规 (`DP_A / DP_B`) | 平均步数 | 25 步耗尽 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **G4（Lynx）** | `Qwen3.5-9B` + **D1 Lynx Know-how 蒸馏数据** | **82.18%** | **83.91%** | **91.72%** | 70.90% | **20.00%** (`16/80`) | **17/56** (`0/28` · `17/28`) | 18.21 | 9 |
| **G3（事后 CoT）** | `Qwen3.5-9B` + **D3 前沿教师因果事后 CoT** | 76.89% | 79.62% | 85.02% | 70.61% | 7.50% (`6/80`) | 0/56 (`0/28` · `0/28`) | 19.14 | 15 |
| **G2（纯轨迹）** | `Qwen3.5-9B` + **D2 纯操作动作轨迹数据** | 62.32% | 66.16% | 72.13% | 56.21% | 0.00% (`0/80`) | 0/56 (`0/28` · `0/28`) | 17.81 | 19 |
| **G0（9B 底座）** | `Qwen3.5-9B` 零样本未微调底座 | 53.54% | 62.38% | 61.57% | 63.73% | 2.50% (`2/80`) | 0/56 (`0/28` · `0/28`) | 16.10 | 6 |
| **G1（前沿参照）** | `codex/gpt-6.2-sol` 零样本外部参照 | 64.69% | 72.36% | 59.91% | **93.12%** | **40.00%** (`32/80`) | 0/56 (`0/28` · `0/28`) | **7.94** | **0** |

> 完整统计检验表、排除全部 20 道预付款题后的 60 题泛化校验（`+5.20 pp` 隐性 Know-how、`15/60` vs `6/60` Strict）以及逐案错误剖析，详见 **[中文学术技术报告](docs/TECHNICAL-REPORT.zh-CN.md)** 与 **[English Technical Report](docs/TECHNICAL-REPORT.md)**。

---

## 核心技术问答（FAQ）

### 1. 直接把业务规则写进 Skills、System Prompt 或挂 RAG 不行吗？为什么还要蒸馏进模型权重？

仅靠上下文注入（Skills / Prompt / RAG）在真实企业复杂业务中面临双重硬约束：

- **隐性 Know-how 很难凭空写成完备的 Skills**：大量关键执行口径（如藏在供应商备注里的产能上限、跨系统异常处理、分档开票习惯）散落在老员工的实际工作流里，团队往往拿不出覆盖全部边界的无歧义文档。**Lynx Cognition 引擎**先从真实工作现场还原候选分叉，再经确认沉淀为结构化资产。
- **规则复杂度升高后，纯上下文注入必然出现注意力稀释与遗漏**：Distyl AI 的 **[IFScale](https://arxiv.org/abs/2507.11538)** 对 20 个前沿模型做了高密度指令评测，发现在 500 条并发约束下最强模型的遵循率也降至约 `68%` 并出现系统性漏项；ACL 2025 的 **[RuleArena](https://arxiv.org/abs/2412.08972)** 同样证实，即使把完整规则放进上下文，模型在真实多步规则与算术推理中仍频繁漏判；而 Microsoft Research 的 **[OPCD](https://arxiv.org/abs/2602.12275)** 与 **[Experience Distillation](https://arxiv.org/abs/2607.21051)** 均证明，把上下文与交互经验蒸馏内化进模型参数可显著提升闭卷表现（后者保留 ≥ `64.8%` 的上下文增益，而直接对原始轨迹做 SFT 仅恢复 `3.8%`）。
- **参数内化与 Skills 互补而非对立**：与 ICLR 2026 **[ACE](https://arxiv.org/abs/2510.04618)**、**[Agent KB](https://arxiv.org/abs/2507.06229)** 和 **[COLLEAGUE.SKILL](https://arxiv.org/abs/2605.31264)** 的思路一致，Lynx 将同一份确认经验分层承载——**稳定多步查验与决策习惯进模型权重**，**易变常数进可审计 Skills / 参数表**，**精确金额公式归确定性校验器**。

### 2. 为什么直接录屏或蒸馏原始操作步骤（`D2` 纯轨迹 SFT）没用，甚至会让表现进一步下降？

在我们的受控消融中，纯操作轨迹微调（`G2`）拿到了最低的训练 Loss（`0.1851`），但闭卷严苛通关率却**跌至 `0.00%`（`0/80`）**——甚至低于未微调的 9B 零样本底座（`2.50%`，`2/80`），同时 25 步耗尽卡死数暴增 3 倍以上（`6 → 19` 题）。

这并非孤例，多篇一线研究已独立证实同一规律：NVIDIA 的 **[ProCUA-SFT](https://arxiv.org/abs/2606.17321)** 报告显示，在 `UI-TARS 7B` 上直接使用 `AgentNet` 的 `22.5K` 条原始人类操作轨迹微调，**OSWorld 成功率反而从 `26.3%` 暴跌至 `8%–10%`**，改用经因果清洗与对齐的数据管线后才跃升至 `45.0%`；**[Experience Distillation](https://arxiv.org/abs/2607.21051)** 亦在 749 项软件工程与交互任务上发现，直接对原始交互轨迹做 SFT 仅能恢复 **`3.8%`** 的上下文经验增益；GAIR 的 **[PC Agent](https://arxiv.org/abs/2412.17589)** / ICLR 2026 **[PC Agent-E](https://arxiv.org/abs/2505.13909)** 与 NeurIPS 2025 **[OpenCUA](https://arxiv.org/abs/2508.09123)** 也共同验证了：**少量高质量、带状态与推理锚定的经验数据，远胜海量裸动作模仿。**

### 3. 用前沿大模型事后看日志补写 CoT 再蒸馏（`D3`）还不够吗？

当 `codex/gpt-6.2-sol` 按逐步因果遮罩对完全相同的 `1,162` 步补写事后推理（`D3`）后，基础工具调用明显改善（隐性 Know-how `76.89%`、通关 `6/80`），但**无法从表面动作里凭空恢复未写明的企业阈值**——训练切片预付款门槛覆盖为 `0/16`，闭卷预付款金额检查为 `0/56`。加入确认 Know-how 编译后（`D1`），隐性 Know-how 再涨 **`+5.29 pp`**（`p = 0.00024`）、严苛通关率跃升至 **`2.67 倍`**（`16/80` vs `6/80`，`p = 0.0129`），比例预付款从 `0/28` 突破至 `17/28`；且即便**剔除全部 20 道预付款题**，在其余 60 道题上 `G4` 依然领先 `G3` **`+5.20 pp`** 隐性 Know-how 与 **`2.5 倍`** 严苛通关率（`15/60` vs `6/60`）。

这一现象同样有扎实的学术机理支撑：Peng 等人在 **[Reverse CoT Post-hoc Rationalization](https://arxiv.org/abs/2602.14469)** 中系统证明，看着“已知答案/已发生动作”反向补写 CoT 会引发**事后合理化（Post-hoc Rationalization）与训练-推理分布错位**——教师模型在锚定既有结果替动作“圆场”，而不是从动作前可见线索真正推导出决策；去除这种锚定后，蒸馏学生模型可再提升最高 `10` 个百分点。Arcuschin 等人的 **[CoT Reasoning in the Wild Is Not Always Faithful](https://arxiv.org/abs/2503.08679)** 也证实，即便是前沿推理模型在自然场景下也普遍存在隐式事后合理化，不能把事后补写的 CoT 等同于真实业务决策依据。

### 4. 前沿大模型本身越来越强（`G1` 严格通关达 `40%`），为什么还要蒸馏开源小模型？

前沿模型强在通用规划（`G1` 在显式筛单 `Medium` 题上达 `93.12%`），但天然缺少企业私有规则（全局隐性 Know-how 仅 `64.69%`，预付款 `0/56`）。Mercor × Ramp 的 **[APEX-Accounting](https://arxiv.org/abs/2607.27189)** 在 160 道私有企业会计多步任务上同样发现，9 个前沿模型连续 8 次一致成功的 `Pass^8` 最高仅 `2.6%`。这也印证了 David Silver 与 Richard S. Sutton 在 ***Welcome to the Era of Experience***（2025）中指出的范式拐点：静态互联网文本预训练正在触顶，面向真实世界的智能体能力跃升越来越取决于**带环境反馈的交互经验数据**。同时，**[Experience Distillation](https://arxiv.org/abs/2607.21051)** 证明经验蒸馏在样本效率上比传统强化学习高 **`≥ 9.6 倍`**——在 Lynx 引擎下，仅需约 **`$30`** 构建成本即可把 9B 开源模型训至 `82.18%` 隐性业务 Know-how 遵循率并单卡 `48GB` 私有化部署；沉淀下来的经验数据独立于具体权重，底座模型换代时可直接复用。

### 5. 为什么评测用 9 个结构化 ERP 工具而不是模拟鼠标点击？如何保证没有测试集泄漏？

- **规划与视觉定位解耦（学术界共识）**：Simular Research 的 **[Agent S2](https://arxiv.org/abs/2504.00906)** 与 Microsoft Research 的 **[GUI-360°](https://arxiv.org/abs/2511.04307)** 均指出，将高层业务规划与底层像素点击强耦合在单一模型中会引发严重干扰，现代桌面智能体评测正普遍采用**高层决策/结构化 API 编排与底层 GUI 视觉定位解耦**的设计。本基准在真实 Odoo 19 JSON-2 RPC 工具上评测，正是为了把**业务判断与隐性业务 Know-how 遵循能力**同浏览器像素/DOM 抖动噪声严格剥离；全部 5 组共享完全一致的 9 工具接口规范。
- **严格隔离、防泄漏**：60 训练题与 80 测试题 ID 零交集，SKU 与客户引用号均做任务级独立加盐；规则库仅基于训练集确认说明构造，不接触任何测试题文件；全部切片通过 `0/1,162` 因果穿越审计，均可运行 `python3 -B scripts/verify_provenance.py` 一键复核。

### 6. 如果企业的审批门槛或账期政策明天改了，微调过的模型是不是立刻作废？

不需要频繁重训。结合 **[ACE](https://arxiv.org/abs/2510.04618)**（增量手册演化而非推倒重写）、**[RuleArena](https://arxiv.org/abs/2412.08972)**（精确规则与算术交由确定性工具）与 **[COLLEAGUE.SKILL](https://arxiv.org/abs/2605.31264)**（将稳定的心智模型/能力层与可版本化更新的规则层分离）的分层架构：高频变动的具体常数（如 `$250` 固定预付款、审批额度）放在有版本控制的参数表与实时 ERP 主数据里，改制当天即生效；精确财务公式由确定性 `Decimal` 校验器把关；相对稳定的跨系统查验习惯与长链路规划能力沉淀在仅 `346 MB` 的轻量 LoRA 中，按需增量刷新单次仅需单卡约 `67` 分钟。

---

## 能力边界与后续演进

本仓库完整公开全部原始预测 JSONL、`G4` 全部 80 题交互轨迹与失败归因，便于独立复核（详见 [技术报告 §4.4 & §5](docs/TECHNICAL-REPORT.zh-CN.md)）：

- **任意固定金额常数（**`TIER_DP_A`**）**：`G4` 学会了比例预付款（`TIER_DP_B`，`17/28`），但在不透明固定金额 `$250`（`TIER_DP_A`）上为 `0/28`——精确制度常数应由外挂参数表直接提供，而不必硬塞进小模型权重。
- **神经网络算术与四阶段超长链路**：`20` 题未通过毛利门槛（含 11 题算术/选品误差），最长四阶段题型（`07_mixed_invoicing`）有 `7/10` 题漏开票——提示生产运行时应配合确定性 `Decimal` 校验与阶段状态检查。
- **单一种子与步数预算**：`v1` 采用固定 `seed = 42` 与 `5 epochs`（`G4` 为 `55` 步、`G3` 为 `45` 步）；多种子（`43, 44`）、等步数消融以及更多行业场景将在后续版本持续扩展。

---

## 如何验证

全部 140 道题、3 组同源训练数据（`D1 / D2 / D3`）、5 组 400 条原始评测日志、完整训练/评测代码，以及**三组训好的 `Qwen3.5-9B` LoRA 权重（🤗 [`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`](https://huggingface.co/lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora)，根目录为 `G4_s42`，`controls/` 下含 `G3_s42` 与 `G2_s42`）**均已开源。**把下面任意一段 Prompt 直接复制给任何 AI（Claude Code、Codex、Cursor、Antigravity、OpenCode 等）都行**，让它替你独立验证：

### 1. 用公开数据快速核验（无需 GPU / Docker，约 1 分钟）

核查数据完整性、确认 `D1 / D2 / D3` 动作轨迹完全一致、审计是否存在测试题泄漏或因果穿越，并从原始日志重算全部指标与 p 值。

```text
请帮我独立核验 https://github.com/elliothux/lynx-cognition-bench 这个开源 Benchmark 仓库的真实性与结论是否成立（如果当前目录已经是该仓库就直接检查，否则先 git clone 下来）。不要轻信 README 里写的数字，请按以下步骤亲自跑完并给我一份简明的中文核验报告：

1. 运行 `python3 -B scripts/verify_provenance.py`，校验 140 道题与评测记录完整性、训练集与测试集是否零交集、`strip_reasoning(D1) == D2 == strip_reasoning(D3)` 同源轨迹不变量是否严格成立，以及 5 组共 400 条官方评测记录是否完整且无基础设施报错。
2. 创建 Python 虚拟环境并安装 `scripts/host-requirements.txt`，依次运行：
   - 离线单元测试：`.venv/bin/python -B -m unittest discover -s tests -v`
   - 训前泄漏与因果穿越审计：`.venv/bin/python -B -m audit.audit_sft_slices --slices d1 d2 d3 --out work/audit-check`
   - 10,000 次配对 Bootstrap 统计复算：`.venv/bin/python -B -m eval.compute_d1v2_s42_report --g4-v2-jsonl reports/eval-causal-d1v2-s42/G4_s42.jsonl --out-json work/repro_comparison.json --out-md work/repro_comparison.md`
3. 抽查 `datasets/d1_lynx_distilled.jsonl`、`datasets/d2_raw_action.jsonl`、`datasets/d3_posthoc_cot.jsonl` 与 `reports/eval-causal-d1v2-s42/G4_s42.jsonl` 的原始记录，核对重算结果与 `README.zh-CN.md` 声称的核心指标（Strict Pass@1、Tacit Policy、Overall Rubric、p 值、胜负平）是否完全一致。
4. 最后用通俗易懂的语言告诉我：每一项检查是否通过、有没有造假或数据泄漏嫌疑、以及你对这份基准结论的独立判断。
```

### 2. 下载公开权重直接闭卷重测，或从头后训练复现（需单卡 GPU + Docker）

不想只核对已有日志？你可以**直接从 Hugging Face 拉取我们训好的 LoRA 权重（`lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora`）**跳过 67 分钟训练直接跑真实 Odoo 19 闭卷重测，也可以用本仓库数据从头亲手后训练 `Qwen/Qwen3.5-9B`（单卡约 67 分钟，总成本约 `$30`）。

```text
请帮我在当前这台带 GPU 和 Docker 的机器上，在真实 Odoo 19 环境中独立验证 https://github.com/elliothux/lynx-cognition-bench 的模型效果（如尚未克隆请先 git clone）。先问我选哪条路径：
- 路径 A（最快，跳过训练）：直接运行 `hf download lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora --local-dir work/hf-adapters` 下载已发布的 LoRA 权重（根目录是 G4_s42，controls/G3_s42 与 controls/G2_s42 为对照组）；
- 路径 B（从头后训练）：安装 `training/requirements-gpu.txt`，用 `training/train_qwen35_lora.py` 对 `Qwen/Qwen3.5-9B` 在 `datasets/d1_lynx_distilled.jsonl` 上重训 G4（`--group G4 --seed 42 --per-device-batch-size 4 --split-overflow-turns --expected-turns 1162 --use-liger --output-dir work/checkpoints/G4_repro`），如我确认算力充足也一并重训 G2 / G3。

拿到权重后，请按步骤执行并汇报结果：
1. 运行 `python3 -B scripts/verify_provenance.py` 确认数据与评测契约完整性。
2. 启动真实 Odoo Community 19.0 + PostgreSQL 18.7 并发评测环境（依次运行 `eval.bootstrap_eval_base`、`docker compose -p lynx-bench-eval -f eval/compose.eval-pool.yaml up -d`、`eval.prebake_eval_templates --workers 4`），用 `eval/serve_vllm_qwen35.sh`（vLLM 0.35.0）加载 LoRA 权重，并运行 `eval.run_eval_matrix` 完成 80 道闭卷测试题评测。
3. 用 `eval.compute_d1v2_s42_report` 对实测结果重新计算 10,000 次配对 Bootstrap 统计表，并与仓库 `reports/` 中的官方结果对比，告诉我各项核心指标是否成功复现。
```

**手动命令行参考（供工程人员直接在终端执行）**

#### 1. 离线快速核验与图表重绘（无需 GPU / Docker）

```bash
# 零依赖加密核验 140 题 1,120 文件哈希、评测契约、规则库、D1/D2/D3 同源不变量及 400 条评测记录
python3 -B scripts/verify_provenance.py

# 从 reports/ 实测数据一键重新生成全部 12 张中英文高清矢量图
python3 -B scripts/generate_figures.py

# 运行离线单元测试、训前静态审计与 10,000 次配对 Bootstrap 统计复算
python3 -m venv .venv && .venv/bin/pip install -r scripts/host-requirements.txt
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B -m audit.audit_sft_slices --slices d1 d2 d3 --out work/audit-check
.venv/bin/python -B -m eval.compute_d1v2_s42_report \
  --g4-v2-jsonl reports/eval-causal-d1v2-s42/G4_s42.jsonl \
  --out-json work/repro_comparison.json --out-md work/repro_comparison.md
```

#### 2. 直接下载公开 LoRA 权重（或真机 BF16 LoRA 重训，约 67 分钟）

```bash
# 方式 A：直接从 Hugging Face 下载三组已训练 LoRA 权重（根目录 G4_s42，controls/ 含 G3_s42 & G2_s42）
hf download lynx-cognition/lynx-cognition-bench-v1-qwen3.5-9b-lora --local-dir work/hf-adapters

# 方式 B：如需从头复现 BF16 LoRA 微调（Qwen/Qwen3.5-9B，单张 A100-80GB 约 67 分钟）
uv pip install --python .venv/bin/python --override training/requirements-gpu.txt -r training/requirements-gpu.txt
.venv/bin/python -B training/train_qwen35_lora.py \
  --group G4 --dataset datasets/d1_lynx_distilled.jsonl \
  --seed 42 --per-device-batch-size 4 --split-overflow-turns \
  --expected-turns 1162 --use-liger --output-dir work/checkpoints/G4_s42
```

#### 3. 启动真实 Odoo 19 + PostgreSQL 18 并发靶场并运行闭卷评测

```bash
.venv/bin/python -B -m eval.bootstrap_eval_base
docker compose -p lynx-bench-eval -f eval/compose.eval-pool.yaml up -d
.venv/bin/python -B -m eval.prebake_eval_templates --workers 4
export VLLM_API_KEY="local-eval-key"
bash eval/serve_vllm_qwen35.sh   # 终端 1 启动 vLLM 0.35.0
.venv/bin/python -B -m eval.run_eval_matrix --groups eval/groups.example.json --group G4_s42 --results-dir work/eval-run --workers 4
```



---

## 题库来源、开源致谢与参考文献

### Domain 1 题库来源（`tasks/`）

`tasks/` 目录**仅收录本次** `v1` **评测使用的 140 道采购与开票题**（不含上游 300 题库中的其余 226 道未用题型）：

- **74 道上游原题**：直接取自 [`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9)（`CC0-1.0`）`tasks_ui/` 下的 8 类目标题型（锁定版本记录见 [manifests/provenance.json](manifests/provenance.json)）。
- **66 道同源求解扩充题（`2300`–`2365`）**：使用同一上游版本的官方 `generate-tasks` 求解器以固定种子 `seed=20261209` 确定性生成（`scripts/erp-extension.toml`，独立重复生成结果完全一致）。
- **最小环境适配**：仅对多容器隔离所需的连接初始化与输出路径环境变量做了最小适配，**未修改任何业务判分条件、金额公式或权重**。

### 引用的开源仓库与许可

- [`agentic-labs/erp-bench`](https://github.com/agentic-labs/erp-bench/tree/ceba3880af555129b5278e056a0c20f2fb5a0ba9)（`CC0-1.0`）— Domain 1 上游题库与生成器（许可全文见 [docs/UPSTREAM-ERP-BENCH-LICENSE](docs/UPSTREAM-ERP-BENCH-LICENSE)）。
- [`elliothux/open-compute`](https://github.com/elliothux/open-compute)（[`open-compute.dev`](https://open-compute.dev)）— 轻量自主计算底座。
- [`odoo/odoo`](https://github.com/odoo/odoo)（`LGPL-3.0`，Community `19.0`）与 [`postgres/postgres`](https://github.com/postgres/postgres)（`PostgreSQL License`，`18.7`）— 真实 ERP 与数据库评测靶场。
- [`Qwen/Qwen3.5-9B`](https://huggingface.co/Qwen/Qwen3.5-9B)（`Apache-2.0`）— 开源 9B 基座模型。
- [`huggingface/transformers`](https://github.com/huggingface/transformers)（`Apache-2.0`）、[`huggingface/peft`](https://github.com/huggingface/peft)（`Apache-2.0`）、[`linkedin/Liger-Kernel`](https://github.com/linkedin/Liger-Kernel)（`BSD-2-Clause`）、[`fla-org/flash-linear-attention`](https://github.com/fla-org/flash-linear-attention)（`MIT`）、[`vllm-project/vllm`](https://github.com/vllm-project/vllm)（`Apache-2.0`）、[`odoo/odoo-client-lib`](https://github.com/odoo/odoo-client-lib)（`LGPL-3.0`）。

本仓库一方代码与文档基于 **MIT License**（[LICENSE](LICENSE)）开源，完整第三方软件许可清单见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。

### 参考文献（18 篇核心论文）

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
18. **COLLEAGUE.SKILL** — Zhou et al., *COLLEAGUE.SKILL: Automated AI Skill Generation via Expert Knowledge Distillation* ([arXiv:2605.31264](https://arxiv.org/abs/2605.31264)); 另见 David Silver & Richard S. Sutton, *Welcome to the Era of Experience* (2025, MIT Press preview).

---

## 引用方式

```bibtex
@misc{lynx_cognition_bench_2026,
  title        = {Lynx Cognition Bench: A Controlled Benchmark for Real-World Workplace Know-How Distillation},
  author       = {{Lynx Cognition Team}},
  year         = {2026},
  howpublished = {\url{https://github.com/elliothux/lynx-cognition-bench}},
  note         = {v1 Domain 1 (Enterprise ERP) built on agentic-labs/erp-bench (CC0-1.0) with live Odoo Community 19.0 and PostgreSQL 18.7}
}
```
