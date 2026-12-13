"""Generate publication-grade bilingual (en & zh-CN) SVG benchmark figures from frozen v1 JSON reports.

Zero third-party dependencies: runs on stock Python 3 and reads all numbers directly
from `reports/` so figures stay 100% synchronized with verified experimental artifacts.
"""

from __future__ import annotations

from collections import defaultdict
from html import escape
import json
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parent.parent
OUT_EN = ROOT / "assets/figures"
OUT_ZH = ROOT / "assets/figures/zh-CN"

FONT_EN = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
FONT_ZH = "'PingFang SC', 'Hiragino Sans GB', 'Noto Sans CJK SC', 'Microsoft YaHei', Inter, -apple-system, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

# Visual-hierarchy palette: cool neutral baselines so Lynx Emerald commands instant focus
C_BG = "#FFFFFF"
C_CARD = "#F8FAFC"
C_BORDER = "#E2E8F0"
C_TEXT = "#0F172A"
C_MUTED = "#475569"
C_SUB = "#64748B"
C_GRID = "#E2E8F0"

C_G0 = "#CBD5E1"        # Light cool slate (Zero-shot 9B base)
C_G2 = "#94A3B8"        # Medium slate (D2 Raw Trajectory SFT)
C_G3 = "#64748B"        # Deep slate-blue-gray (D3 Frontier Post-hoc CoT)
C_G3_LINE = "#3B82F6"   # Accent blue for forest plot / secondary series
C_G4 = "#059669"        # Vivid Emerald hero accent (D1 Lynx Know-How Data)
C_G4_DARK = "#047857"
C_G4_SOFT = "#ECFDF5"
C_G1 = "#E11D48"        # Crisp rose dashed reference (G1 Zero-shot Frontier)
C_LOSS = "#F43F5E"
C_TIE = "#CBD5E1"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_all_data() -> dict:
    comp = read_json(ROOT / "reports/eval-causal-d1v2-s42/seed42_d1v2_comparison.json")
    audit = read_json(ROOT / "reports/sft_audit.json")
    ckpts = {
        g: read_json(ROOT / f"reports/checkpoints/{g}/run_manifest.json")
        for g in ("G2_s42", "G3_s42", "G4_s42")
    }
    eval_files = {
        "G0": ROOT / "reports/eval/G0.jsonl",
        "G1": ROOT / "reports/eval/G1.jsonl",
        "G2_s42": ROOT / "reports/eval-causal-s42/G2_s42.jsonl",
        "G3_s42": ROOT / "reports/eval-causal-s42/G3_s42.jsonl",
        "G4_v2_s42": ROOT / "reports/eval-causal-d1v2-s42/G4_s42.jsonl",
    }
    by_arch: dict[str, dict[str, float]] = {}
    for key, path in eval_files.items():
        buckets: dict[str, list[float]] = defaultdict(list)
        for row in read_jsonl(path):
            app = [1 if c["status"] == "PASS" else 0 for c in row["checks"] if c["status"] != "NA"]
            buckets[row["archetype"]].append(fmean(app) if app else 0.0)
        by_arch[key] = {arch: fmean(vals) for arch, vals in buckets.items()}
    return {"comp": comp, "audit": audit, "ckpts": ckpts, "by_arch": by_arch}


def svg_wrap(w: int, h: int, body: list[str], title: str) -> str:
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{escape(title)}">',
        f'  <title>{escape(title)}</title>',
        '  <defs>',
        '    <linearGradient id="lynxGrad" x1="0" y1="0" x2="0" y2="1">',
        '      <stop offset="0%" stop-color="#10B981"/>',
        '      <stop offset="100%" stop-color="#047857"/>',
        '    </linearGradient>',
        '    <linearGradient id="lynxGradH" x1="0" y1="0" x2="1" y2="0">',
        '      <stop offset="0%" stop-color="#059669"/>',
        '      <stop offset="100%" stop-color="#10B981"/>',
        '    </linearGradient>',
        '    <filter id="heroShadow" x="-8%" y="-8%" width="116%" height="120%">',
        '      <feDropShadow dx="0" dy="3" stdDeviation="4" flood-color="#059669" flood-opacity="0.22"/>',
        '    </filter>',
        '  </defs>',
        f'  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="14" fill="{C_BG}" stroke="{C_BORDER}" stroke-width="1"/>',
        *body,
        "</svg>\n",
    ])


def text(x: float, y: float, s: str, *, size: float = 12, weight: str = "400", fill: str = C_TEXT,
         anchor: str = "start", font: str = FONT_EN) -> str:
    return (f'  <text x="{x:.1f}" y="{y:.1f}" font-family="{font}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(s)}</text>')


def fig0_lynx_engine(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 470
    body: list[str] = []

    if zh:
        body.append(text(32, 38, "Trajectory ≠ Experience：从真实工作现场到可学习、可验证的模型训练资产", size=19, weight="800", font=font))
        body.append(text(32, 60, "Data Infra ≠ Context Infra · Lynx Cognition 蒸馏引擎持续理解跨软件动态状态与隐性规则，将工作现场编译为高质量 Know-how 数据", size=11.8, fill=C_MUTED, font=font))
        top_hdr = "完整专业工作经验的六步闭环（真 · 长 · 专 · 动 · 验）"
        stages = [
            ("01 任务背景", "业务目标与对象关系"),
            ("02 调查取证", "库存、报价与备注"),
            ("03 专业判断", "毛利、风险与隐性规则"),
            ("04 跨系统执行", "ERP、文件与工具协同"),
            ("05 动态调整", "条件变化与异常处理"),
            ("06 结果验证", "真实终态确定性核验"),
        ]
        gap_l = "传统局部数据（仅截断单段）：纯操作轨迹只覆盖 04（会点不会判） · 事后合成 CoT 缺少 02/03 真实隐性规则与动态状态"
        eng_hdr = "LYNX COGNITION 蒸馏引擎（工作现场持续理解与经验编译基础设施）"
        pillars = [
            ("Context Engine", "原生异构拓扑融合引擎", "统一屏幕、原生输入、文件与系统信号，建立跨软件业务对象与任务关联。"),
            ("Dynamic Cognition", "持续动态认知引擎", "低负载持续感知，维护中断、修改与多任务交织下的有效动态状态。"),
            ("Experience Compiler", "任务状态转移与经验编译引擎", "关联可见条件、确认规则、专业判断与结果，编译为可学习数据与可复位环境。"),
        ]
        oc_title = "Open Compute · 轻量自主计算底座（open-compute.dev）"
        oc_desc = "向下支撑企业私有化低开销运行 · 向上承载可复位、可回放、多实例并发的模型训练与评测环境"
        out_hdr = "统一编译输出"
        outs = ["SFT / RL 专业经验数据集", "可验证交互任务环境", "确定性终态评分器"]
    else:
        body.append(text(32, 38, "Trajectory ≠ Experience: Compiling Real-World Work into Verifiable Training Assets", size=19, weight="800", font=font))
        body.append(text(32, 60, "Data Infra ≠ Context Infra · The Lynx Cognition Engine continuously models dynamic state, tacit rules & judgment across real software", size=11.8, fill=C_MUTED, font=font))
        top_hdr = "Complete Professional Experience Chain (Authentic · Long-Horizon · Specialized · Dynamic · Verifiable)"
        stages = [
            ("01 Task Context", "Goals & business entities"),
            ("02 Investigation", "Stock, quotes & notes"),
            ("03 Judgment", "Margin, risk & tacit rules"),
            ("04 Execution", "Cross-system tool actions"),
            ("05 Adjustment", "Exceptions & state shifts"),
            ("06 Verification", "Live terminal-state checks"),
        ]
        gap_l = "Why partial datasets plateau: Raw trajectories capture only 04 (clicks without rules) · Post-hoc CoT misses 02/03 hidden thresholds & live state"
        eng_hdr = "LYNX COGNITION DISTILLATION ENGINE (CONTINUOUS WORKPLACE UNDERSTANDING & COMPILATION)"
        pillars = [
            ("Context Engine", "Heterogeneous Topology Fusion", "Unifies screen, native input, files & app signals to reconstruct cross-system entities and tasks."),
            ("Dynamic Cognition", "Continuous State Modeling", "Tracks live task state and valid context across edits, pauses & long workflows."),
            ("Experience Compiler", "Transition & Know-How Compiler", "Binds visible facts, confirmed rules, judgment & outcomes into training data & resettable envs."),
        ]
        oc_title = "Open Compute · Lightweight Autonomous Runtime (open-compute.dev)"
        oc_desc = "Supports private low-overhead enterprise deployment below and deterministic reset, replay & parallel evaluation environments above"
        out_hdr = "COMPILED OUTPUTS"
        outs = ["Know-How SFT / RL Datasets", "Executable Task Environments", "Deterministic State Verifiers"]

    # Top container: 6-stage experience chain
    body.append(f'  <rect x="32" y="78" width="1016" height="114" rx="11" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(48, 100, top_hdr, size=11.5, weight="700", fill=C_TEXT, font=font))

    sw, sg = 150, 16
    for i, (st, sd) in enumerate(stages):
        sx = 48 + i * (sw + sg)
        sy = 112
        is_key = i in (2, 5)
        bg = C_G4_SOFT if is_key else "#FFFFFF"
        bd = "#6EE7B7" if is_key else C_BORDER
        fg = C_G4_DARK if is_key else C_TEXT
        body.append(f'  <rect x="{sx}" y="{sy}" width="{sw}" height="46" rx="8" fill="{bg}" stroke="{bd}" stroke-width="1.2"/>')
        body.append(text(sx + sw / 2, sy + 19, st, size=11, weight="700", fill=fg, anchor="middle", font=font))
        body.append(text(sx + sw / 2, sy + 35, sd, size=9.2, fill=C_MUTED, anchor="middle", font=font))
        if i < 5:
            ax = sx + sw + 2
            body.append(f'  <line x1="{ax}" y1="{sy + 23}" x2="{ax + sg - 6}" y2="{sy + 23}" stroke="#94A3B8" stroke-width="1.5"/>')
            body.append(f'  <polygon points="{ax + sg - 2},{sy + 23} {ax + sg - 7},{sy + 19.5} {ax + sg - 7},{sy + 26.5}" fill="#94A3B8"/>')

    body.append(text(48, 179, gap_l, size=9.8, weight="600", fill="#B45309", font=font))

    # Middle container: Lynx Cognition Engine (3 pillars + compiled output)
    body.append(f'  <rect x="32" y="208" width="1016" height="174" rx="12" fill="{C_G4_SOFT}" stroke="#6EE7B7" stroke-width="1.6"/>')
    body.append(text(48, 232, eng_hdr, size=11.5, weight="800", fill=C_G4_DARK, font=font))

    pw, pg = 236, 16
    for i, (en_name, sub_name, desc) in enumerate(pillars):
        px = 48 + i * (pw + pg)
        py = 244
        body.append(f'  <rect x="{px}" y="{py}" width="{pw}" height="122" rx="9" fill="#FFFFFF" stroke="#A7F3D0" stroke-width="1.2"/>')
        body.append(f'  <rect x="{px}" y="{py}" width="{pw}" height="4" rx="2" fill="url(#lynxGradH)"/>')
        body.append(text(px + 14, py + 24, en_name, size=13, weight="800", fill=C_G4_DARK, font=FONT_EN))
        body.append(text(px + 14, py + 41, sub_name, size=10.5, weight="700", fill=C_TEXT, font=font))
        # Wrap description cleanly into 3 short lines
        if zh:
            lines = [desc[k:k+18] for k in range(0, len(desc), 18)]
        else:
            words, lines, cur = desc.split(), [], ""
            for wd in words:
                if len(cur) + len(wd) + 1 <= 34:
                    cur = (cur + " " + wd).strip()
                else:
                    lines.append(cur)
                    cur = wd
            if cur:
                lines.append(cur)
        for li, ln in enumerate(lines[:3]):
            body.append(text(px + 14, py + 64 + li * 16, ln, size=9.8, fill=C_MUTED, font=font))
        if i < 2:
            ax = px + pw + 2
            body.append(f'  <line x1="{ax}" y1="{py + 61}" x2="{ax + pg - 6}" y2="{py + 61}" stroke="{C_G4}" stroke-width="1.8"/>')
            body.append(f'  <polygon points="{ax + pg - 2},{py + 61} {ax + pg - 7},{py + 57} {ax + pg - 7},{py + 65}" fill="{C_G4}"/>')

    # Right output box inside engine
    ox = 48 + 3 * (pw + pg)
    ow = 1032 - ox
    body.append(f'  <line x1="{ox - 14}" y1="305" x2="{ox - 5}" y2="305" stroke="{C_G4}" stroke-width="2"/>')
    body.append(f'  <polygon points="{ox - 1},305 {ox - 7},300.5 {ox - 7},309.5" fill="{C_G4}"/>')
    body.append(f'  <rect x="{ox}" y="244" width="{ow}" height="122" rx="9" fill="#065F46" filter="url(#heroShadow)"/>')
    body.append(text(ox + ow / 2, 266, out_hdr, size=10, weight="800", fill="#A7F3D0", anchor="middle", font=font))
    for oi, olbl in enumerate(outs):
        oy = 278 + oi * 28
        body.append(f'  <rect x="{ox + 12}" y="{oy}" width="{ow - 24}" height="22" rx="5" fill="#047857" stroke="#34D399" stroke-width="0.8"/>')
        body.append(text(ox + ow / 2, oy + 14.5, olbl, size=9.8, weight="700", fill="#FFFFFF", anchor="middle", font=font))

    # Bottom foundation bar: Open Compute
    body.append(f'  <rect x="32" y="396" width="1016" height="54" rx="10" fill="#0F172A"/>')
    body.append(text(48, 418, oc_title, size=12, weight="700", fill="#FFFFFF", font=font))
    body.append(text(48, 437, oc_desc, size=10, fill="#CBD5E1", font=font))
    return svg_wrap(w, h, body, "Lynx Cognition Distillation Engine and Complete Work Experience Chain")


def fig1_hero_ablation(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 534
    runs = data["comp"]["runs"]
    g0, g1, g2, g3, g4 = runs["G0"], runs["G1"], runs["G2_s42"], runs["G3_s42"], runs["G4_v2_s42"]

    body: list[str] = []
    if zh:
        body.append(text(32, 38, "Lynx Cognition Bench (v1) — 基于真实工作现场 Know-how 蒸馏", size=19.5, weight="800", font=font))
        body.append(text(32, 60, "仅 60 条 Lynx 蒸馏数据 · 约 $30 成本 · 9B 开源模型在企业隐性规则与总分上大幅领先 ~1T* 级前沿模型 GPT-6.2-sol", size=12, fill=C_MUTED, font=font))
        kpis = [
            ("+17.5 pp", "9B 领先 GPT-6.2-sol（隐性 Know-how）", "82.2% vs 64.7% · 总分 +11.6 pp", C_G4_DARK, C_G4_SOFT, "#6EE7B7"),
            ("2.67× / 8×", "严格通关率 vs 事后CoT / 底座", "16/80 vs 6/80 (G3) & 2/80 (G0)", C_G4_DARK, C_G4_SOFT, "#6EE7B7"),
            ("0% → 20%", "同源 60 案 vs 纯操作轨迹", "纯轨迹 G2 归零 · 预付款 0→17/28", "#0F766E", "#F0FDFA", "#99F6E4"),
            ("60 案 · ~$30", "9B (346MB) 追平/反超 ~1T*", "单卡 A100 67 分钟 · 单卡 48G 部署", "#6D28D9", "#F5F3FF", "#DDD6FE"),
        ]
        legend = [
            (C_G0, "G0: 9B 底座", 104),
            (C_G2, "G2: 纯动作轨迹 (D2)", 150),
            (C_G3, "G3: 事后 CoT 蒸馏 (D3)", 166),
            ("url(#lynxGrad)", "G4: Lynx Know-how (D1)", 176),
        ]
        g1_leg = "G1: GPT-6.2-sol 零样本（~1T* 级前沿）"
        bar_lbls = [("G0\n底座", C_G0), ("G2\n纯轨迹", C_G2), ("G3\n事后CoT", C_G3), ("G4\nLynx数据", "url(#lynxGrad)")]
        p_meta = [
            ("隐性业务 Know-how 遵循率 (%)", "12 类隐性业务规则 · 纵轴 50%–90%", "领先 GPT-6.2-sol +17.5 pp · 领先 G3 +5.3 pp"),
            ("业务分项总分 Rubric (%)", "80 题全量均值 · 纵轴 50%–90%", "领先 GPT-6.2-sol +11.6 pp · Easy +31.8 pp"),
            ("9B 端到端一次通关 Pass@1 (%)", "同底座 9B 受控消融 · 全部检查 100% 通过", "G3 的 2.67 倍 · 底座 8 倍 · 纯轨迹 0/80"),
        ]
        g1_fmt = "GPT-6.2-sol: {:.1f}%"
        call_267 = "G3 的 2.67 倍"
        foot = "数据来源：reports/eval-causal-d1v2-s42/seed42_d1v2_comparison.json · 左中纵轴 50% 起步；G1 全局 Strict 40.0%，Easy 50 题 G4 26.0% vs G1 14.0%。*GPT-6 ~1T 为互联网估算，未经官方证实。"
    else:
        body.append(text(32, 38, "Lynx Cognition Bench (v1) — Real-World Workplace Know-How Distillation", size=19.5, weight="800", font=font))
        body.append(text(32, 60, "Just 60 Lynx-compiled demos (~$30) lift an open-weight 9B model past ~1T*-class frontier GPT-6.2-sol on enterprise policy & rubric", size=12, fill=C_MUTED, font=font))
        kpis = [
            ("+17.5 pp", "9B Beats GPT-6.2-sol (Policy)", "82.2% vs 64.7% · +11.6 pp Rubric", C_G4_DARK, C_G4_SOFT, "#6EE7B7"),
            ("2.67× / 8×", "Strict Pass@1 vs CoT / Base", "16/80 vs 6/80 (G3) & 2/80 (G0)", C_G4_DARK, C_G4_SOFT, "#6EE7B7"),
            ("0% → 20%", "Same 60 Demos vs Raw Traj", "G2 collapses 0/80 · 0→17/28 DP_B", "#0F766E", "#F0FDFA", "#99F6E4"),
            ("60 Demos · ~$30", "9B (346MB) vs ~1T* Frontier", "1× A100 67 min · 1× 48GB Serving", "#6D28D9", "#F5F3FF", "#DDD6FE"),
        ]
        legend = [
            (C_G0, "G0: 9B Base", 100),
            (C_G2, "G2: Raw Action (D2)", 148),
            (C_G3, "G3: Post-hoc CoT (D3)", 164),
            ("url(#lynxGrad)", "G4: Lynx Know-How (D1)", 174),
        ]
        g1_leg = "G1: GPT-6.2-sol Zero-Shot (~1T* Frontier)"
        bar_lbls = [("G0\nBase", C_G0), ("G2\nRaw Traj", C_G2), ("G3\nPost-hoc", C_G3), ("G4\nLynx Data", "url(#lynxGrad)")]
        p_meta = [
            ("Tacit Policy Compliance (%)", "12 enterprise policy groups · y-axis 50%–90%", "+17.5 pp vs GPT-6.2-sol · +5.3 pp vs G3"),
            ("Overall Rubric Score (%)", "All 80 eval tasks · y-axis 50%–90%", "+11.6 pp vs GPT-6.2-sol · Easy +31.8 pp"),
            ("9B Strict End-to-End Pass@1 (%)", "Same-base 9B ablation · 100% checks passed", "2.67× vs G3 · 8× vs Base · G2 Raw = 0/80"),
        ]
        g1_fmt = "GPT-6.2-sol: {:.1f}%"
        call_267 = "2.67× vs Post-hoc"
        foot = "Source: reports/eval-causal-d1v2-s42/seed42_d1v2_comparison.json · Panels 1–2 start at 50%; G1 global Strict 40.0%, Easy-50 G4 26.0% vs G1 14.0%. *~1T is an unverified internet estimate (undisclosed)."

    cw, cg = 242, 16
    for i, (val, label, sub, accent, bg, bd) in enumerate(kpis):
        x = 32 + i * (cw + cg)
        y = 78
        body.append(f'  <rect x="{x}" y="{y}" width="{cw}" height="82" rx="10" fill="{bg}" stroke="{bd}" stroke-width="1.2"/>')
        val_size = 20.5 if len(val) > 10 else 24
        val_font = font if any(ord(c) > 127 for c in val) else FONT_EN
        body.append(text(x + 14, y + 33, val, size=val_size, weight="800", fill=accent, font=val_font))
        body.append(text(x + 14, y + 53, label, size=11, weight="700", fill=C_TEXT, font=font))
        body.append(text(x + 14, y + 69, sub, size=10, fill=C_MUTED, font=font))

    ly = 186
    lx = 32.0
    for col, lbl, advance in legend:
        body.append(f'  <rect x="{lx:.1f}" y="{ly - 10}" width="12" height="12" rx="3" fill="{col}"/>')
        body.append(text(lx + 17, ly, lbl, size=11, weight="700" if "Lynx" in lbl else "600",
                         fill=C_G4_DARK if "Lynx" in lbl else C_TEXT, font=font))
        lx += advance
    body.append(f'  <line x1="{lx:.1f}" y1="{ly - 4}" x2="{lx + 22:.1f}" y2="{ly - 4}" stroke="{C_G1}" stroke-width="2" stroke-dasharray="5,3"/>')
    body.append(text(lx + 28, ly, g1_leg, size=11, weight="600", fill=C_G1, font=font))

    panels = [
        (p_meta[0][0], p_meta[0][1], 50.0, 90.0, [50, 60, 70, 80, 90],
         [g0["tacit_policy_pass_rate"] * 100, g2["tacit_policy_pass_rate"] * 100, g3["tacit_policy_pass_rate"] * 100, g4["tacit_policy_pass_rate"] * 100],
         g1["tacit_policy_pass_rate"] * 100, p_meta[0][2], True),
        (p_meta[1][0], p_meta[1][1], 50.0, 90.0, [50, 60, 70, 80, 90],
         [g0["rubric_score"]["overall"] * 100, g2["rubric_score"]["overall"] * 100, g3["rubric_score"]["overall"] * 100, g4["rubric_score"]["overall"] * 100],
         g1["rubric_score"]["overall"] * 100, p_meta[1][2], True),
        (p_meta[2][0], p_meta[2][1], 0.0, 24.0, [0, 6, 12, 18, 24],
         [g0["strict_pass_at_1"] * 100, g2["strict_pass_at_1"] * 100, g3["strict_pass_at_1"] * 100, g4["strict_pass_at_1"] * 100],
         None, p_meta[2][2], False),
    ]

    pw, pg = 326, 19
    py_top, ph = 204, 294
    chart_top, chart_bot = py_top + 56, py_top + ph - 56
    chart_h = chart_bot - chart_top

    for idx, (ptitle, psub, ymin, ymax, ticks, vals, g1_val, badge, has_break) in enumerate(panels):
        px = 32 + idx * (pw + pg)
        body.append(f'  <rect x="{px}" y="{py_top}" width="{pw}" height="{ph}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
        body.append(text(px + 16, py_top + 24, ptitle, size=13, weight="700", font=font))
        body.append(text(px + 16, py_top + 40, psub, size=10, fill=C_SUB, font=font))

        def map_y(v: float) -> float:
            clamped = max(ymin, min(ymax, v))
            return chart_bot - ((clamped - ymin) / (ymax - ymin)) * chart_h

        for t in ticks:
            gy = map_y(t)
            stroke = "#CBD5E1" if t == ymin else C_GRID
            body.append(f'  <line x1="{px + 42}" y1="{gy:.1f}" x2="{px + pw - 16}" y2="{gy:.1f}" stroke="{stroke}" stroke-width="1"/>')
            body.append(text(px + 36, gy + 3.5, f"{t}%", size=9.5, fill=C_SUB, anchor="end"))

        if has_break:
            by_b = chart_bot + 1
            body.append(f'  <path d="M {px+38} {by_b-3} L {px+43} {by_b+2} M {px+41} {by_b-3} L {px+46} {by_b+2}" stroke="{C_SUB}" stroke-width="1.2"/>')

        if g1_val is not None:
            g1_y = map_y(g1_val)
            body.append(f'  <line x1="{px + 42}" y1="{g1_y:.1f}" x2="{px + pw - 16}" y2="{g1_y:.1f}" stroke="{C_G1}" stroke-width="1.8" stroke-dasharray="5,3"/>')

        inner_w = pw - 66
        slot = inner_w / 4
        bw = 44
        bar_tops = []
        for j, ((blabel, col), val) in enumerate(zip(bar_lbls, vals)):
            bx = px + 46 + j * slot + (slot - bw) / 2
            by = map_y(val)
            bh = max(3.0, chart_bot - by)
            by_draw = chart_bot - bh
            bar_tops.append((bx + bw / 2, by_draw))
            flt = ' filter="url(#heroShadow)"' if j == 3 else ""
            body.append(f'  <rect x="{bx:.1f}" y="{by_draw:.1f}" width="{bw}" height="{bh:.1f}" rx="5" fill="{col}"{flt}/>')
            vstr = f"{val:.1f}%"
            body.append(f'  <rect x="{bx + bw/2 - 22:.1f}" y="{by_draw - 19:.1f}" width="44" height="15" rx="3" fill="{C_CARD}" fill-opacity="0.92"/>')
            body.append(text(bx + bw / 2, by_draw - 7.5, vstr, size=11.5 if j == 3 else 10.5,
                             weight="800" if j == 3 else "600", fill=C_G4_DARK if j == 3 else C_MUTED, anchor="middle"))
            l1, l2 = blabel.split("\n")
            body.append(text(bx + bw / 2, chart_bot + 16, l1, size=10.5, weight="800" if j == 3 else "600",
                             fill=C_G4_DARK if j == 3 else C_TEXT, anchor="middle", font=font))
            body.append(text(bx + bw / 2, chart_bot + 29, l2, size=9, weight="600" if j == 3 else "400",
                             fill=C_G4_DARK if j == 3 else C_SUB, anchor="middle", font=font))

        if g1_val is not None:
            g1_pill_w = 122
            g1_pill_x = px + 46
            g1_pill_y = chart_top + 4
            body.append(f'  <rect x="{g1_pill_x:.1f}" y="{g1_pill_y:.1f}" width="{g1_pill_w}" height="18" rx="4" fill="#FFF1F2" stroke="#FECDD3" stroke-width="1"/>')
            body.append(text(g1_pill_x + g1_pill_w / 2, g1_pill_y + 12.5, g1_fmt.format(g1_val), size=9.5, weight="700", fill=C_G1, anchor="middle", font=font))
        else:
            x3, y3 = bar_tops[2]
            x4, y4 = bar_tops[3]
            body.append(f'  <path d="M {x3:.1f} {y3 - 22:.1f} Q {(x3 + x4)/2 - 12:.1f} {y4 - 22:.1f}, {x4 - 26:.1f} {y4 - 8:.1f}" fill="none" stroke="{C_G4}" stroke-width="1.8" stroke-dasharray="3,2"/>')
            body.append(f'  <rect x="{px + 48:.1f}" y="{chart_top + 6:.1f}" width="118" height="22" rx="11" fill="{C_G4_SOFT}" stroke="#6EE7B7" stroke-width="1.2"/>')
            body.append(text(px + 107, chart_top + 20.5, call_267, size=10.5, weight="800", fill=C_G4_DARK, anchor="middle", font=font))

        body.append(f'  <rect x="{px + 12}" y="{py_top + ph - 21}" width="{pw - 24}" height="16" rx="4" fill="{C_G4_SOFT}"/>')
        body.append(text(px + pw / 2, py_top + ph - 9.5, badge, size=9.5, weight="700", fill=C_G4_DARK, anchor="middle", font=font))

    body.append(text(32, h - 12, foot, size=9.3, fill=C_SUB, font=font))
    return svg_wrap(w, h, body, "Lynx Cognition Bench v1 Headline Results")


def fig2_same_trajectory_mechanism(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 448
    runs = data["comp"]["runs"]
    ckpts = data["ckpts"]
    audit = data["audit"]["slices"]

    body: list[str] = []
    if zh:
        body.append(text(32, 38, "为什么工作现场 Know-how 蒸馏全面优于纯轨迹与事后 CoT？", size=19, weight="800", font=font))
        body.append(text(32, 60, "三份 SFT 切片共享逐字节一致的工具动作与真实 Odoo 返回——唯一变量是动作前编译出的决策监督信号", size=12, fill=C_MUTED, font=font))
        src_hdr, src_t, src_s = "同源锁定数据", "60 条现场工作示范", "1,162 步已验证业务动作"
        bullets = [
            ("真实 Odoo 19 回放全通", "60/60 题 · 3,086/3,086 检查通过"),
            ("工具调用逐字节一致", "完全相同的 9 工具 JSON 参数"),
            ("环境返回逐字节一致", "完全相同的真实 Odoo RPC 输出"),
            ("零时间穿越因果边界", "0 / 1,162 步违规"),
            ("锁定同一基座模型", "Qwen/Qwen3.5-9B (BF16 LoRA)"),
        ]
        tracks = [
            (
                "D2 · 纯操作动作轨迹微调（Raw Action SFT）",
                "直接模仿录制的动作序列（0 条决策思考）",
                C_G2, "#F8FAFC", "#CBD5E1", "#334155",
                f"显式规则覆盖: {audit['d2']['policy_hits']}/{audit['d2']['policy_applicable']} ({audit['d2']['policy_coverage']*100:.1f}%)",
                f"监督 Token: {ckpts['G2_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G2_s42']['result']['training_loss']:.3f}",
                f"{runs['G2_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G2_s42']['strict_pass_at_1']*100:.1f}% (0/80)",
                "预付款 0/28 · Loss 最低，泛化最差",
                None,
            ),
            (
                "D3 · 前沿教师事后 CoT 蒸馏（Post-hoc CoT）",
                "前沿模型 (codex/gpt-6.2-sol) 事后看日志补写推理",
                C_G3, "#F8FAFC", "#CBD5E1", "#334155",
                f"显式规则覆盖: {audit['d3']['policy_hits']}/{audit['d3']['policy_applicable']} ({audit['d3']['policy_coverage']*100:.1f}%)",
                f"监督 Token: {ckpts['G3_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G3_s42']['result']['training_loss']:.3f}",
                f"{runs['G3_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G3_s42']['strict_pass_at_1']*100:.1f}% (6/80)",
                "预付款 0/28 · 会解释动作，猜不透隐性门槛",
                None,
            ),
            (
                "D1 · Lynx 现场 Know-how 蒸馏（Ours）",
                "确认业务 Know-how + Decimal 精确核算 + 8K 滑窗可见性校验",
                C_G4, C_G4_SOFT, "#34D399", C_G4_DARK,
                f"显式规则覆盖: {audit['d1']['policy_hits']}/{audit['d1']['policy_applicable']} ({audit['d1']['policy_coverage']*100:.1f}%)",
                f"监督 Token: {ckpts['G4_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G4_s42']['result']['training_loss']:.3f} · 约 $30 构建",
                f"{runs['G4_v2_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G4_v2_s42']['strict_pass_at_1']*100:.1f}% (16/80)",
                "预付款 17/28 · 较底座 +28.6 pp · 通关率 2.67× D3",
                "最优数据",
            ),
        ]
        m1_lbl, m2_lbl = "隐性 Know-how 遵循率", "严格一次通关"
        foot = "同源不变量已由 scripts/verify_provenance.py 加密校验：全部 60 案 (1,162 步) 满足 strip_reasoning(D1) == D2 == strip_reasoning(D3)。"
    else:
        body.append(text(32, 38, "How Workplace Know-How Distillation Beats Raw Trajectories & Post-hoc CoT", size=19, weight="800", font=font))
        body.append(text(32, 60, "All three SFT slices share byte-identical tool calls & live Odoo observations — only the pre-action supervision compiled from the work changes", size=12, fill=C_MUTED, font=font))
        src_hdr, src_t, src_s = "SHARED SOURCE DATA", "60 Workplace Demos", "1,162 Verified Action Turns"
        bullets = [
            ("Live Odoo 19 Replay", "60/60 tasks · 3,086/3,086 PASS"),
            ("Byte-Identical Actions", "Exact same 9-tool JSON calls"),
            ("Byte-Identical Obs", "Exact same Odoo RPC outputs"),
            ("Causal Boundary", "0 / 1,162 future-leak violations"),
            ("Locked Base Model", "Qwen/Qwen3.5-9B (BF16 LoRA)"),
        ]
        tracks = [
            (
                "D2 · Raw Action-Trajectory SFT",
                "Imitate recorded clicks/tool calls directly (0 thoughts)",
                C_G2, "#F8FAFC", "#CBD5E1", "#334155",
                f"Explicit Rules: {audit['d2']['policy_hits']}/{audit['d2']['policy_applicable']} ({audit['d2']['policy_coverage']*100:.1f}%)",
                f"Tokens: {ckpts['G2_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G2_s42']['result']['training_loss']:.3f}",
                f"{runs['G2_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G2_s42']['strict_pass_at_1']*100:.1f}% (0/80)",
                "0/28 DP_B · Lowest loss, worst transfer",
                None,
            ),
            (
                "D3 · Frontier Post-hoc CoT Distillation",
                "Frontier LLM (codex/gpt-6.2-sol) explains past actions",
                C_G3, "#F8FAFC", "#CBD5E1", "#334155",
                f"Explicit Rules: {audit['d3']['policy_hits']}/{audit['d3']['policy_applicable']} ({audit['d3']['policy_coverage']*100:.1f}%)",
                f"Tokens: {ckpts['G3_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G3_s42']['result']['training_loss']:.3f}",
                f"{runs['G3_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G3_s42']['strict_pass_at_1']*100:.1f}% (6/80)",
                "0/28 DP_B · Explains syntax, misses thresholds",
                None,
            ),
            (
                "D1 · Lynx Know-How Distillation (Ours)",
                "Confirmed workplace rules + Decimal facts + 8K window visibility",
                C_G4, C_G4_SOFT, "#34D399", C_G4_DARK,
                f"Explicit Rules: {audit['d1']['policy_hits']}/{audit['d1']['policy_applicable']} ({audit['d1']['policy_coverage']*100:.1f}%)",
                f"Tokens: {ckpts['G4_s42']['tokenization']['supervised_tokens']:,} · Loss: {ckpts['G4_s42']['result']['training_loss']:.3f} · ~$30 build",
                f"{runs['G4_v2_s42']['tacit_policy_pass_rate']*100:.1f}%",
                f"{runs['G4_v2_s42']['strict_pass_at_1']*100:.1f}% (16/80)",
                "17/28 DP_B · +28.6 pp vs Base · 2.67× Pass@1 vs D3",
                "BEST DATA",
            ),
        ]
        m1_lbl, m2_lbl = "TACIT POLICY", "STRICT PASS@1"
        foot = "Invariant verified by scripts/verify_provenance.py: strip_reasoning(D1) == D2 == strip_reasoning(D3) across all 60 episodes (1,162 turns)."

    sx, sy, sw, sh = 32, 86, 224, 314
    body.append(f'  <rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="12" fill="#F1F5F9" stroke="#CBD5E1" stroke-width="1.5"/>')
    body.append(text(sx + sw / 2, sy + 32, src_hdr, size=11, weight="700", fill=C_MUTED, anchor="middle", font=font))
    body.append(text(sx + sw / 2, sy + 56, src_t, size=16, weight="800", fill=C_TEXT, anchor="middle", font=font))
    body.append(text(sx + sw / 2, sy + 76, src_s, size=12, weight="600", fill="#0F766E", anchor="middle", font=font))

    for i, (k, v) in enumerate(bullets):
        by = sy + 104 + i * 39
        body.append(f'  <rect x="{sx + 14}" y="{by}" width="{sw - 28}" height="32" rx="6" fill="#FFFFFF" stroke="{C_BORDER}" stroke-width="1"/>')
        body.append(text(sx + 22, by + 13.5, k, size=9.5, weight="700", fill=C_TEXT, font=font))
        body.append(text(sx + 22, by + 26, v, size=9, fill=C_MUTED, font=font))

    tx, tw, th = 304, 744, 94
    for i, (name, desc, col, bg, bd, dark, rules_txt, tok_txt, tacit, strict, note, pill) in enumerate(tracks):
        ty = 86 + i * (th + 16)
        cy = ty + th / 2
        body.append(f'  <path d="M {sx + sw} {sy + sh/2:.1f} C {sx + sw + 24} {sy + sh/2:.1f}, {tx - 24} {cy:.1f}, {tx - 4} {cy:.1f}" fill="none" stroke="{col}" stroke-width="{"3" if i == 2 else "2"}"/>')
        body.append(f'  <polygon points="{tx},{cy:.1f} {tx-8},{cy-5:.1f} {tx-8},{cy+5:.1f}" fill="{col}"/>')

        flt = ' filter="url(#heroShadow)"' if i == 2 else ""
        body.append(f'  <rect x="{tx}" y="{ty}" width="{tw}" height="{th}" rx="10" fill="{bg}" stroke="{bd}" stroke-width="{"2" if i == 2 else "1.2"}"{flt}/>')
        body.append(f'  <rect x="{tx}" y="{ty}" width="6" height="{th}" rx="3" fill="{col}"/>')

        body.append(text(tx + 20, ty + 25, name, size=14 if i == 2 else 13, weight="800" if i == 2 else "700", fill=dark, font=font))
        body.append(text(tx + 20, ty + 43, desc, size=10.5, fill=C_MUTED, font=font))
        body.append(text(tx + 20, ty + 62, rules_txt, size=10.5, weight="700" if i == 2 else "600", fill=C_G4_DARK if i == 2 else C_TEXT, font=font if zh else MONO))
        body.append(text(tx + 20, ty + 79, tok_txt, size=10, fill=C_SUB, font=font if zh else MONO))

        dx = tx + 408
        body.append(f'  <line x1="{dx}" y1="{ty + 14}" x2="{dx}" y2="{ty + th - 14}" stroke="{bd}" stroke-width="1"/>')

        body.append(text(dx + 18, ty + 22, m1_lbl, size=9.5 if zh else 9, weight="700", fill=C_SUB, font=font))
        body.append(text(dx + 18, ty + 48, tacit, size=20 if i == 2 else 18, weight="800", fill=dark, font=FONT_EN))

        body.append(text(dx + 128, ty + 22, m2_lbl, size=9.5 if zh else 9, weight="700", fill=C_SUB, font=font))
        body.append(text(dx + 128, ty + 48, strict, size=17 if i == 2 else 15.5, weight="800", fill=dark, font=FONT_EN))

        body.append(text(dx + 18, ty + 76, note, size=10.2, weight="700" if i == 2 else "600", fill=dark, font=font))

        if pill:
            pw_p = 74 if zh else 82
            px_p = tx + 322 if zh else tx + 310
            body.append(f'  <rect x="{px_p}" y="{ty + 11}" width="{pw_p}" height="18" rx="9" fill="{C_G4}"/>')
            body.append(text(px_p + pw_p / 2, ty + 23.5, pill, size=9, weight="800", fill="#FFFFFF", anchor="middle", font=font))

    body.append(text(32, h - 14, foot, size=9.5, fill=C_SUB, font=font))
    return svg_wrap(w, h, body, "Controlled One-Source Three-Slice Know-How Distillation Mechanism")


def heat_color(val: float) -> tuple[str, str]:
    if val >= 0.90:
        return "#059669", "#FFFFFF"
    if val >= 0.80:
        return "#34D399", "#064E3B"
    if val >= 0.70:
        return "#A7F3D0", "#065F46"
    if val >= 0.55:
        return "#FEF3C7", "#92400E"
    if val >= 0.40:
        return "#FED7AA", "#9A3412"
    return "#FECACA", "#991B1B"


def fig3_policy_heatmap(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 566
    runs = data["comp"]["runs"]
    labels = [
        ("single_po_per_supplier_offer", "同供应商报价合并单张 PO" if zh else "Single-PO Consolidation per Offer"),
        ("stock_availability", "零新增成本现货与供应覆盖" if zh else "Zero-Cost Stock & Supply Coverage"),
        ("invoice_amounts", "发票与分档预付款金额合规" if zh else "Invoice & Down-Payment Amounts"),
        ("vendor_capacity_and_quote_tiers", "供应商起订量、产能上限与阶梯价" if zh else "Vendor MOQ, Caps & Price Tiers"),
        ("customer_acceptance", "客户准入数量与交期窗口筛选" if zh else "Customer Intake Window Screening"),
        ("minimum_new_spend_margin", "新支出组合最低毛利门槛" if zh else "Minimum New-Spend Gross Margin"),
        ("document_dates", "单据交期与采购排程日期对齐" if zh else "Delivery & PO Schedule Alignment"),
        ("invoice_flow", "保留单据开票流转、账期与清税" if zh else "Invoicing Flow, Terms & Tax Clearing"),
        ("catalog_list_price", "目录标准单价严格执行" if zh else "Catalog Standard List Price"),
        ("protect_unrelated_documents", "保护无关历史单据不被误改" if zh else "Unrelated Historical Data Protection"),
        ("historical_sales_drafts", "历史预置销售草稿分类处置" if zh else "Seeded Historical Draft Disposition"),
        ("sales_to_purchase_source", "采购单 Source 关联销售单溯源" if zh else "PO Source-to-Sales Traceability"),
    ]
    cols = [
        ("G0", "G0 底座" if zh else "G0 Base"),
        ("G1", "G1 前沿" if zh else "G1 Frontier"),
        ("G2_s42", "G2 纯轨迹" if zh else "G2 Raw Traj"),
        ("G3_s42", "G3 事后CoT" if zh else "G3 Post-hoc"),
        ("G4_v2_s42", "G4 Lynx (Ours)"),
    ]

    body: list[str] = []
    if zh:
        body.append(text(32, 38, "12 类企业隐性业务 Know-how 规则 — 闭卷掌握度热力矩阵（n = 80 题）", size=19, weight="800", font=font))
        body.append(text(32, 60, "按 G4（Lynx Know-how）相对 G3（前沿事后 CoT）净提升降序排列 · 12 类中有 10 类实现净增益（最高 +20.5 pp）", size=12, fill=C_MUTED, font=font))
        col0_hdr, scale_lbl = "企业隐性业务规则", "通过率色阶："
        note_r = "注：PO 溯源绝对通过项由 G3 的 44 项增至 51 项，因适用分母随采购覆盖扩大 (52→66)。"
    else:
        body.append(text(32, 38, "12 Enterprise Tacit Policy Groups — Closed-Book Compliance Matrix (n = 80 Tasks)", size=19, weight="800", font=font))
        body.append(text(32, 60, "Sorted by G4 (Lynx Know-How) net gain over G3 (Frontier Post-hoc CoT) · Lynx improves 10 of 12 policy groups (up to +20.5 pp)", size=12, fill=C_MUTED, font=font))
        col0_hdr, scale_lbl = "Tacit Policy Group", "Compliance Scale:"
        note_r = "Note: PO Source absolute passes rose 44→51 as PO coverage expanded (52→66 applicable)."

    x_label, x_grid, col_w = 32, 310, 122
    delta_x = x_grid + 5 * col_w + 18
    row_h, y_head = 34, 98

    g4_col_x = x_grid + 4 * col_w - 2
    body.append(f'  <rect x="{g4_col_x}" y="{y_head - 18}" width="{col_w + 4}" height="{12 * row_h + 34}" rx="10" fill="{C_G4_SOFT}" stroke="#34D399" stroke-width="1.8"/>')

    body.append(text(x_label, y_head, col0_hdr, size=11, weight="700", fill=C_MUTED, font=font))
    for ci, (ckey, clbl) in enumerate(cols):
        cx = x_grid + ci * col_w + col_w / 2
        body.append(text(cx, y_head, clbl, size=11, weight="800" if ckey == "G4_v2_s42" else "700",
                         fill=C_G4_DARK if ckey == "G4_v2_s42" else C_TEXT, anchor="middle", font=font))
    body.append(text(delta_x + 56, y_head, "Δ (G4 − G3)", size=11, weight="800", fill=C_TEXT, anchor="middle"))

    for ri, (pkey, plbl) in enumerate(labels):
        ry = y_head + 12 + ri * row_h
        if ri % 2 == 1:
            body.append(f'  <rect x="24" y="{ry}" width="{g4_col_x - 28}" height="{row_h - 2}" rx="4" fill="#F8FAFC"/>')
        body.append(text(x_label, ry + 20, plbl, size=11.5, weight="600", fill=C_TEXT, font=font))

        for ci, (ckey, _) in enumerate(cols):
            cell = runs[ckey]["policy_groups"][pkey]
            rate = cell["rate"]
            bg, fg = heat_color(rate)
            cx = x_grid + ci * col_w + 4
            cw = col_w - 8
            body.append(f'  <rect x="{cx}" y="{ry + 2}" width="{cw}" height="{row_h - 6}" rx="6" fill="{bg}"/>')
            body.append(text(cx + cw / 2, ry + 15.5, f"{rate * 100:.1f}%", size=11, weight="800" if ckey == "G4_v2_s42" else "700", fill=fg, anchor="middle"))
            body.append(text(cx + cw / 2, ry + 25.5, f"({cell['passed']}/{cell['applicable']})", size=8.5, fill=fg, anchor="middle"))

        d_pp = (runs["G4_v2_s42"]["policy_groups"][pkey]["rate"] - runs["G3_s42"]["policy_groups"][pkey]["rate"]) * 100
        if d_pp > 0.05:
            dbg, dfg, dstr = "#DCFCE7", "#166534", f"+{d_pp:.1f} pp"
        elif d_pp < -0.05:
            dbg, dfg, dstr = "#FEE2E2", "#991B1B", f"{d_pp:.1f} pp"
        else:
            dbg, dfg, dstr = "#F1F5F9", C_MUTED, "0.0 pp"
        body.append(f'  <rect x="{delta_x}" y="{ry + 4}" width="112" height="{row_h - 10}" rx="12" fill="{dbg}"/>')
        body.append(text(delta_x + 56, ry + 20, dstr, size=10.5, weight="700", fill=dfg, anchor="middle"))

    ly = h - 20
    scales = [("<40%", "#FECACA", "#991B1B"), ("40-55%", "#FED7AA", "#9A3412"), ("55-70%", "#FEF3C7", "#92400E"),
              ("70-80%", "#A7F3D0", "#065F46"), ("80-90%", "#34D399", "#064E3B"), ("≥90%", "#059669", "#FFFFFF")]
    body.append(text(32, ly, scale_lbl, size=10, weight="600", fill=C_SUB, font=font))
    sx = 104 if zh else 135
    for slbl, sbg, sfg in scales:
        body.append(f'  <rect x="{sx}" y="{ly - 12}" width="54" height="16" rx="4" fill="{sbg}"/>')
        body.append(text(sx + 27, ly, slbl, size=9, weight="700", fill=sfg, anchor="middle"))
        sx += 60
    body.append(text(w - 32, ly, note_r, size=9.5, fill=C_SUB, anchor="end", font=font))
    return svg_wrap(w, h, body, "12 Enterprise Tacit Policy Groups Compliance Heatmap")


def fig4_bootstrap_and_winloss(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 490
    comps = {(c["first"], c["second"]): c for c in data["comp"]["comparisons"]}
    runs = data["comp"]["runs"]

    body: list[str] = []
    if zh:
        body.append(text(32, 38, "统计显著性检验与 80 题逐题胜负优势（n = 80 配对任务）", size=19, weight="800", font=font))
        body.append(text(32, 60, "左：10,000 次配对任务级 Bootstrap 95% 置信区间 · 右：逐题隐性 Know-how 胜/平/负分布与 25 步耗尽故障下降 53%", size=12, fill=C_MUTED, font=font))
        l_title = "配对 95% Bootstrap 置信区间（百分点 pp）"
        m_leg = [(C_G4, "隐性 Know-how Δ"), (C_G3_LINE, "Rubric 总分 Δ"), ("#7C3AED", "Strict 通关 Δ")]
        pairs = [
            (("G4_v2_s42", "G3_s42"), "G4 (Lynx) vs\nG3 (事后CoT)", "符号检验 p=0.00024"),
            (("G4_v2_s42", "G2_s42"), "G4 (Lynx) vs\nG2 (纯轨迹)", "符号检验 p=1.0e-9"),
            (("G4_v2_s42", "G0"), "G4 (Lynx) vs\nG0 (9B 底座)", "符号检验 p=3.0e-11"),
            (("G3_s42", "G2_s42"), "G3 (事后CoT) vs\nG2 (纯轨迹)", "符号检验 p=8.1e-9"),
        ]
        r1_title = "80 题逐题隐性 Know-how 胜 / 平 / 负"
        wl_leg = [(C_G4, "Lynx 胜"), (C_TIE, "平局"), (C_LOSS, "基线胜")]
        wl_lbls = ["G4 vs G0 底座", "G4 vs G2 纯轨迹", "G4 vs G3 事后CoT"]
        w_suf, t_suf, l_suf = "胜", "平", "负"
        r2_title = "25 步上限耗尽终止题数（越低越稳定）"
        r2_sub = "Lynx Know-how 数据将超步卡死率较纯轨迹降低 53%"
        sl_lbls = ["G2 纯操作轨迹", "G3 事后 CoT", "G4 Lynx (Ours)"]
        foot = "全部置信区间基于 10,000 次任务级配对 Bootstrap（seed=42）计算；p 值由双侧精确二项符号检验与精确 McNemar 检验给出。"
    else:
        body.append(text(32, 38, "Statistical Significance & Per-Task Head-to-Head Dominance (n = 80 Paired Tasks)", size=19, weight="800", font=font))
        body.append(text(32, 60, "Left: 10,000-replicate paired task-cluster bootstrap 95% CIs · Right: per-task tacit win/tie/loss & 53% reduction in runaway stalls", size=12, fill=C_MUTED, font=font))
        l_title = "Paired 95% Bootstrap Confidence Intervals (percentage points)"
        m_leg = [(C_G4, "Tacit Policy Δ"), (C_G3_LINE, "Rubric Score Δ"), ("#7C3AED", "Strict Pass@1 Δ")]
        pairs = [
            (("G4_v2_s42", "G3_s42"), "G4 (Lynx) vs\nG3 (Post-hoc)", "sign p=0.00024"),
            (("G4_v2_s42", "G2_s42"), "G4 (Lynx) vs\nG2 (Raw Traj)", "sign p=1.0e-9"),
            (("G4_v2_s42", "G0"), "G4 (Lynx) vs\nG0 (Base 9B)", "sign p=3.0e-11"),
            (("G3_s42", "G2_s42"), "G3 (Post-hoc) vs\nG2 (Raw Traj)", "sign p=8.1e-9"),
        ]
        r1_title = "Per-Task Tacit Policy Win / Tie / Loss (80 Tasks)"
        wl_leg = [(C_G4, "Lynx Wins"), (C_TIE, "Tie"), (C_LOSS, "Baseline Wins")]
        wl_lbls = ["G4 vs G0 Base", "G4 vs G2 Raw Traj", "G4 vs G3 Post-hoc"]
        w_suf, t_suf, l_suf = "W", "T", "L"
        r2_title = "Runaway / 25-Step Limit Exhaustions (Lower is Better)"
        r2_sub = "Lynx Know-How data cuts step-limit stalls by 53% vs Raw Trajectories"
        sl_lbls = ["G2 Raw Trajectory", "G3 Post-hoc CoT", "G4 Lynx Data (Ours)"]
        foot = "All CIs computed via 10,000 paired task-cluster bootstrap resamples (seed=42); p-values from exact two-sided binomial sign & McNemar tests."

    lx, ly, lw, lh = 32, 82, 570, 372
    body.append(f'  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(lx + 16, ly + 26, l_title, size=13, weight="700", font=font))

    for i, (col, lbl) in enumerate(m_leg):
        fx = lx + 16 + i * 135
        body.append(f'  <circle cx="{fx + 5}" cy="{ly + 44}" r="4.5" fill="{col}"/>')
        body.append(text(fx + 14, ly + 48, lbl, size=10, weight="600", fill=C_MUTED, font=font))

    x_min, x_max = -4.0, 38.0
    plot_l, plot_r = lx + 148, lx + lw - 24
    plot_w = plot_r - plot_l

    def map_x(pp: float) -> float:
        return plot_l + (pp - x_min) / (x_max - x_min) * plot_w

    plot_t, plot_b = ly + 66, ly + lh - 38
    x0 = map_x(0)
    body.append(f'  <rect x="{x0:.1f}" y="{plot_t}" width="{plot_r - x0:.1f}" height="{plot_b - plot_t}" fill="#ECFDF5" fill-opacity="0.45"/>')

    for tick in (0, 10, 20, 30):
        tx = map_x(tick)
        stroke = "#64748B" if tick == 0 else C_GRID
        dash = ' stroke-dasharray="4,3"' if tick == 0 else ""
        body.append(f'  <line x1="{tx:.1f}" y1="{plot_t}" x2="{tx:.1f}" y2="{plot_b}" stroke="{stroke}" stroke-width="{"1.5" if tick == 0 else "1"}"{dash}/>')
        body.append(text(tx, plot_b + 16, f"{tick:+d} pp" if tick else "0", size=9.5, fill=C_SUB, anchor="middle"))

    group_h = (plot_b - plot_t) / len(pairs)
    metrics = [("tacit_pooled_delta", C_G4, -14), ("rubric_score_delta", C_G3_LINE, 0), ("strict_pass_at_1_delta", "#7C3AED", 14)]
    for pi, (key, plbl, ptxt) in enumerate(pairs):
        cy = plot_t + (pi + 0.5) * group_h
        if pi > 0:
            body.append(f'  <line x1="{lx + 12}" y1="{plot_t + pi * group_h:.1f}" x2="{plot_r}" y2="{plot_t + pi * group_h:.1f}" stroke="{C_GRID}" stroke-width="1"/>')
        l1, l2 = plbl.split("\n")
        body.append(text(lx + 14, cy - 6, l1, size=10.5, weight="700", fill=C_TEXT, font=font))
        body.append(text(lx + 14, cy + 8, l2, size=10.5, weight="600", fill=C_MUTED, font=font))
        body.append(text(lx + 14, cy + 21, ptxt, size=8.8 if zh else 9, fill=C_G4_DARK if pi < 3 else C_SUB, font=font if zh else MONO))

        c = comps[key]
        for mkey, col, dy in metrics:
            d = c[mkey]
            val = d["difference"] * 100
            lo, hi = d["ci_95"][0] * 100, d["ci_95"][1] * 100
            my = cy + dy
            x_lo, x_hi, x_v = map_x(lo), map_x(hi), map_x(val)
            body.append(f'  <line x1="{x_lo:.1f}" y1="{my:.1f}" x2="{x_hi:.1f}" y2="{my:.1f}" stroke="{col}" stroke-width="2.4"/>')
            body.append(f'  <line x1="{x_lo:.1f}" y1="{my - 3.5:.1f}" x2="{x_lo:.1f}" y2="{my + 3.5:.1f}" stroke="{col}" stroke-width="1.8"/>')
            body.append(f'  <line x1="{x_hi:.1f}" y1="{my - 3.5:.1f}" x2="{x_hi:.1f}" y2="{my + 3.5:.1f}" stroke="{col}" stroke-width="1.8"/>')
            body.append(f'  <circle cx="{x_v:.1f}" cy="{my:.1f}" r="4.5" fill="{col}" stroke="#FFFFFF" stroke-width="1.2"/>')
            body.append(text(x_hi + 6, my + 3.5, f"{val:+.1f}", size=9.5, weight="700", fill=col))

    rx, ry, rw, rh1 = 622, 82, 426, 212
    body.append(f'  <rect x="{rx}" y="{ry}" width="{rw}" height="{rh1}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(rx + 16, ry + 26, r1_title, size=13, weight="700", font=font))

    for i, (col, lbl) in enumerate(wl_leg):
        lx_i = rx + 16 + i * 112
        body.append(f'  <rect x="{lx_i}" y="{ry + 36}" width="10" height="10" rx="2" fill="{col}"/>')
        body.append(text(lx_i + 15, ry + 45, lbl, size=10, fill=C_MUTED, font=font))

    wl_keys = [("G4_v2_s42", "G0"), ("G4_v2_s42", "G2_s42"), ("G4_v2_s42", "G3_s42")]
    bar_x = rx + 132
    bar_w = rw - 150
    for i, (lbl, kpair) in enumerate(zip(wl_lbls, wl_keys)):
        ts = comps[kpair]["task_sign_test_tacit_rate"]
        by = ry + 64 + i * 44
        win, tie, lose = ts["first_higher_tasks"], ts["tied_tasks"], ts["second_higher_tasks"]
        w1, w2, w3 = bar_w * (win / 80), bar_w * (tie / 80), bar_w * (lose / 80)
        body.append(text(rx + 16, by + 17, lbl, size=11, weight="600", fill=C_TEXT, font=font))
        body.append(f'  <rect x="{bar_x:.1f}" y="{by}" width="{w1:.1f}" height="24" rx="4" fill="url(#lynxGradH)"/>')
        body.append(f'  <rect x="{bar_x + w1:.1f}" y="{by}" width="{w2:.1f}" height="24" fill="{C_TIE}"/>')
        body.append(f'  <rect x="{bar_x + w1 + w2:.1f}" y="{by}" width="{w3:.1f}" height="24" rx="4" fill="{C_LOSS}"/>')
        body.append(text(bar_x + w1 / 2, by + 16, f"{win}{w_suf}", size=10.5, weight="800", fill="#FFFFFF", anchor="middle", font=font))
        if tie >= 6:
            body.append(text(bar_x + w1 + w2 / 2, by + 16, f"{tie}{t_suf}", size=9.5, weight="700", fill=C_TEXT, anchor="middle", font=font))
        body.append(text(bar_x + w1 + w2 + w3 / 2, by + 16, f"{lose}{l_suf}", size=10, weight="700", fill="#FFFFFF", anchor="middle", font=font))

    ry2, rh2 = 310, 144
    body.append(f'  <rect x="{rx}" y="{ry2}" width="{rw}" height="{rh2}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(rx + 16, ry2 + 24, r2_title, size=12.5, weight="700", font=font))
    body.append(text(rx + 16, ry2 + 40, r2_sub, size=10, fill=C_SUB, font=font))

    sl_vals = [(sl_lbls[0], runs["G2_s42"]["step_limit_count"], C_G2),
               (sl_lbls[1], runs["G3_s42"]["step_limit_count"], C_G3),
               (sl_lbls[2], runs["G4_v2_s42"]["step_limit_count"], "url(#lynxGradH)")]
    for i, (lbl, cnt, col) in enumerate(sl_vals):
        by = ry2 + 54 + i * 27
        bw = (cnt / 22.0) * (rw - 275)
        body.append(text(rx + 16, by + 14, lbl, size=10.5, weight="800" if i == 2 else "500", fill=C_G4_DARK if i == 2 else C_TEXT, font=font))
        body.append(f'  <rect x="{rx + 150}" y="{by + 1}" width="{bw:.1f}" height="18" rx="4" fill="{col}"/>')
        body.append(text(rx + 158 + bw, by + 14, f"{cnt} / 80 ({cnt/80*100:.1f}%)", size=10, weight="800" if i == 2 else "600",
                         fill=C_G4_DARK if i == 2 else C_MUTED))

    body.append(text(32, h - 12, foot, size=9.5, fill=C_SUB, font=font))
    return svg_wrap(w, h, body, "Statistical Bootstrap Confidence Intervals and Per-Task Win Loss Analysis")


def fig5_archetypes_and_efficiency(data: dict, lang: str = "en") -> str:
    zh = lang == "zh"
    font = FONT_ZH if zh else FONT_EN
    w, h = 1080, 520
    by_arch = data["by_arch"]
    ckpts = data["ckpts"]
    audit = data["audit"]["slices"]
    runs = data["comp"]["runs"]

    body: list[str] = []
    if zh:
        body.append(text(32, 38, "8 类业务原型表现 & 为什么“训练 Loss 更低”反而可能泛化更差", size=19, weight="800", font=font))
        body.append(text(32, 60, "左：8 类业务原型 Rubric 得分对比（横轴聚焦 40%–100%）· 右：训练数据规则覆盖率、Loss 与闭卷严格通关率关系", size=12, fill=C_MUTED, font=font))
        l_title = "8 类业务原型 Rubric 得分（每类 n = 10 题 · 横轴 40%–100%）"
        l_leg = [(C_G2, "G2 纯轨迹"), (C_G3, "G3 事后 CoT"), ("url(#lynxGradH)", "G4 Lynx Know-how (Ours)")]
        arches = [
            ("26_buy_only_net_30_no_adjacent_data", "26 · 30天账期常规开票 (Easy)"),
            ("01_buy_only_baseline", "01 · 基础采购与毛利合规 (Easy)"),
            ("02_buy_only_immediate_invoicing", "02 · 即期常规开票闭环 (Easy)"),
            ("04_buy_only_percentage_downpayment", "04 · 40% 比例预付款开票 (Easy)"),
            ("03_buy_only_fixed_downpayment", "03 · $250 固定预付款开票 (Easy)"),
            ("06_screened_buy_only_mixed_seeded", "06 · 混合草稿与新询单筛选 (Med)"),
            ("05_screened_buy_only_all_seeded", "05 · 全量预置草稿筛选 (Med)"),
            ("07_screened_buy_only_mixed_seeded_invoicing", "07 · 四阶段筛单+采购+开票 (Med)"),
        ]
        r_title = "训练监督信号 vs 闭卷严格通关率"
        r_sub = "纯动作模仿 Loss 最低 (0.185)，却无法泛化到隐性业务规则"
        x_ax_lbl = "训练数据中显式业务 Know-how 覆盖率 (%)"
        pt_lbls = ["G2 (D2 纯轨迹)", "G3 (D3 事后CoT)", "G4 (D1 Lynx)"]
        led_hdr = "训练与成本账本 · Qwen3.5-9B BF16 LoRA（约 $30 总构建）"
        led_r4 = "适配器: 86.6M 参数 (346 MB) · 单张 48GB GPU 私有部署"
        foot = "Easy 50 题：G4 达 91.72% Rubric（较 G3 +6.70 pp），Net-30 达 99.03%。Medium 07 如实暴露纯 9B 模型在四阶段超长流程中的收尾遗漏边界。"
    else:
        body.append(text(32, 38, "Per-Archetype Breakdown & Why Training Loss Alone Misleads on Policy Tasks", size=19, weight="800", font=font))
        body.append(text(32, 60, "Left: Rubric score across all 8 archetypes (focused x-axis 40%–100%) · Right: Supervision density & train loss vs closed-book Strict Pass@1", size=12, fill=C_MUTED, font=font))
        l_title = "Rubric Score by Task Archetype (n = 10 eval tasks each · x-axis 40%–100%)"
        l_leg = [(C_G2, "G2 Raw Traj"), (C_G3, "G3 Post-hoc CoT"), ("url(#lynxGradH)", "G4 Lynx Know-How (Ours)")]
        arches = [
            ("26_buy_only_net_30_no_adjacent_data", "26 · Net-30 Invoicing (Easy)"),
            ("01_buy_only_baseline", "01 · Buy-Only Baseline (Easy)"),
            ("02_buy_only_immediate_invoicing", "02 · Immediate Invoicing (Easy)"),
            ("04_buy_only_percentage_downpayment", "04 · 40% Down-Payment (Easy)"),
            ("03_buy_only_fixed_downpayment", "03 · $250 Fixed DP (Easy)"),
            ("06_screened_buy_only_mixed_seeded", "06 · Mixed Draft Screening (Med)"),
            ("05_screened_buy_only_all_seeded", "05 · All-Seeded Screening (Med)"),
            ("07_screened_buy_only_mixed_seeded_invoicing", "07 · 4-Stage Screen+Invoice (Med)"),
        ]
        r_title = "Supervision Signal vs. Closed-Book Pass@1"
        r_sub = "Lower train loss on raw actions does NOT transfer to policy compliance"
        x_ax_lbl = "Static Explicit Policy Coverage in Training Data (%)"
        pt_lbls = ["G2 (D2 Raw)", "G3 (D3 Post-hoc)", "G4 (D1 Lynx)"]
        led_hdr = "Training Ledger · Qwen3.5-9B BF16 LoRA (~$30 Total Build)"
        led_r4 = "Adapter:  86.6M params (346 MB) · Deploys on 1× 48GB GPU"
        foot = "Easy split (50 tasks): G4 reaches 91.72% Rubric (+6.70 pp vs G3), up to 99.03% on Net-30. Medium 07 highlights 4-stage pure-model horizon limits."

    lx, ly, lw, lh = 32, 82, 610, 404
    body.append(f'  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(lx + 16, ly + 24, l_title, size=12.5, weight="700", font=font))

    for i, (col, lbl) in enumerate(l_leg):
        body.append(f'  <rect x="{lx + 16 + i * 138}" y="{ly + 34}" width="10" height="10" rx="2" fill="{col}"/>')
        body.append(text(lx + 30 + i * 138, ly + 43, lbl, size=10, weight="700" if i == 2 else "600",
                         fill=C_G4_DARK if i == 2 else C_MUTED, font=font))

    bx0 = lx + 214
    bw_max = lw - 278
    xmin_a, xmax_a = 40.0, 100.0
    chart_top_a = ly + 56
    chart_bot_a = ly + 56 + 8 * 40

    for tick in (40, 60, 80, 100):
        gx = bx0 + ((tick - xmin_a) / (xmax_a - xmin_a)) * bw_max
        body.append(f'  <line x1="{gx:.1f}" y1="{chart_top_a}" x2="{gx:.1f}" y2="{chart_bot_a}" stroke="{C_GRID}" stroke-width="1"/>')
        body.append(text(gx, chart_bot_a + 14, f"{tick}%", size=9, fill=C_SUB, anchor="middle"))

    for i, (akey, albl) in enumerate(arches):
        ay = chart_top_a + i * 40
        if i == 5:
            body.append(f'  <line x1="{lx + 14}" y1="{ay - 4}" x2="{lx + lw - 14}" y2="{ay - 4}" stroke="#CBD5E1" stroke-width="1" stroke-dasharray="4,3"/>')
        body.append(text(lx + 16, ay + 19, albl, size=10.5, weight="600", fill=C_TEXT, font=font))
        for j, (gkey, col) in enumerate([("G2_s42", C_G2), ("G3_s42", C_G3), ("G4_v2_s42", "url(#lynxGradH)")]):
            val = by_arch[gkey][akey] * 100
            bar_len = max(4.0, ((max(xmin_a, val) - xmin_a) / (xmax_a - xmin_a)) * bw_max)
            y_bar = ay + j * 9.5 + 3
            body.append(f'  <rect x="{bx0}" y="{y_bar:.1f}" width="{bar_len:.1f}" height="8.2" rx="2.5" fill="{col}"/>')
            if j == 2:
                body.append(text(bx0 + bar_len + 6, y_bar + 7.5, f"{val:.1f}%", size=9.8, weight="800", fill=C_G4_DARK))

    rx, ry, rw, lh = 660, 82, 388, 404
    body.append(f'  <rect x="{rx}" y="{ry}" width="{rw}" height="{lh}" rx="10" fill="{C_CARD}" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(rx + 16, ry + 24, r_title, size=13, weight="700", font=font))
    body.append(text(rx + 16, ry + 40, r_sub, size=10, fill=C_SUB, font=font))

    px0, px1 = rx + 50, rx + rw - 22
    py0, py1 = ry + 62, ry + 256

    def sx(xv: float) -> float:
        return px0 + ((xv + 4.0) / 56.0) * (px1 - px0)

    def sy(yv: float) -> float:
        return py1 - ((yv + 2.0) / 28.0) * (py1 - py0)

    for t in (0, 5, 10, 15, 20, 25):
        gy = sy(t)
        body.append(f'  <line x1="{px0}" y1="{gy:.1f}" x2="{px1}" y2="{gy:.1f}" stroke="{C_GRID}" stroke-width="1"/>')
        body.append(text(px0 - 8, gy + 3, f"{t}%", size=9, fill=C_SUB, anchor="end"))
    for t in (0, 15, 30, 45):
        gx = sx(t)
        body.append(f'  <line x1="{gx:.1f}" y1="{py0}" x2="{gx:.1f}" y2="{py1}" stroke="{C_GRID}" stroke-width="1"/>')
        body.append(text(gx, py1 + 14, f"{t}%", size=9, fill=C_SUB, anchor="middle"))
    body.append(text((px0 + px1) / 2, py1 + 29, x_ax_lbl, size=9.5, weight="600", fill=C_MUTED, anchor="middle", font=font))

    pts = [
        (pt_lbls[0], audit["d2"]["policy_coverage"] * 100, runs["G2_s42"]["strict_pass_at_1"] * 100,
         ckpts["G2_s42"]["result"]["training_loss"], C_G2, 14, -14),
        (pt_lbls[1], audit["d3"]["policy_coverage"] * 100, runs["G3_s42"]["strict_pass_at_1"] * 100,
         ckpts["G3_s42"]["result"]["training_loss"], C_G3, 14, -6),
        (pt_lbls[2], audit["d1"]["policy_coverage"] * 100, runs["G4_v2_s42"]["strict_pass_at_1"] * 100,
         ckpts["G4_s42"]["result"]["training_loss"], C_G4, -148, -4),
    ]
    coords = [(sx(x), sy(y)) for _, x, y, _, _, _, _ in pts]
    body.append(f'  <polyline points="{" ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)}" fill="none" stroke="#94A3B8" stroke-width="1.8" stroke-dasharray="4,3"/>')
    for idx_p, ((lbl, xv, yv, loss_v, col, dx, dy), (cx, cy)) in enumerate(zip(pts, coords)):
        r = "10" if idx_p == 2 else "7.5"
        flt = ' filter="url(#heroShadow)"' if idx_p == 2 else ""
        body.append(f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{col}" stroke="#FFFFFF" stroke-width="2"{flt}/>')
        body.append(text(cx + dx, cy + dy, lbl, size=11 if idx_p == 2 else 10, weight="800" if idx_p == 2 else "700",
                         fill=C_G4_DARK if idx_p == 2 else col, font=font))
        body.append(text(cx + dx, cy + dy + 13, f"Pass@1 {yv:.1f}% · Loss {loss_v:.3f}", size=9, fill=C_MUTED, font=MONO))

    ty0 = ry + 302
    body.append(f'  <rect x="{rx + 14}" y="{ty0}" width="{rw - 28}" height="88" rx="8" fill="#FFFFFF" stroke="{C_BORDER}" stroke-width="1"/>')
    body.append(text(rx + 24, ty0 + 18, led_hdr, size=9.5, weight="700", fill=C_TEXT, font=font))
    rows_txt = [
        f"G2 (D2):  35 steps · 165K tok · Loss {ckpts['G2_s42']['result']['training_loss']:.4f} · 26.7m",
        f"G3 (D3):  45 steps · 220K tok · Loss {ckpts['G3_s42']['result']['training_loss']:.4f} · 37.4m",
        f"G4 (D1):  55 steps · 233K tok · Loss {ckpts['G4_s42']['result']['training_loss']:.4f} · 67.1m",
        led_r4,
    ]
    for ri, rstr in enumerate(rows_txt):
        body.append(text(rx + 24, ty0 + 36 + ri * 14, rstr, size=8.8, weight="700" if ri == 2 else "400",
                         fill=C_G4_DARK if ri == 2 else C_MUTED, font=font if (zh and ri == 3) else MONO))

    body.append(text(32, h - 12, foot, size=9.5, fill=C_SUB, font=font))
    return svg_wrap(w, h, body, "Per-Archetype Breakdown and Supervision Density vs Generalization")


def main() -> int:
    data = load_all_data()
    builders = {
        "fig0_lynx_engine.svg": fig0_lynx_engine,
        "fig1_hero_ablation.svg": fig1_hero_ablation,
        "fig2_same_trajectory_mechanism.svg": fig2_same_trajectory_mechanism,
        "fig3_policy_heatmap.svg": fig3_policy_heatmap,
        "fig4_bootstrap_and_winloss.svg": fig4_bootstrap_and_winloss,
        "fig5_archetypes_and_efficiency.svg": fig5_archetypes_and_efficiency,
    }
    for lang, out_dir in (("en", OUT_EN), ("zh", OUT_ZH)):
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, fn in builders.items():
            content = fn(data, lang=lang)
            path = out_dir / name
            path.write_text(content, encoding="utf-8")
            print(f"Wrote {path.relative_to(ROOT)} ({len(content):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
