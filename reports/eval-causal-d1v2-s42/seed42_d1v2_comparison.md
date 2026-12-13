# ERP-Bench Phase 2 (`seed=42`) Closed-Book Evaluation Report — `G4_s42 (D1-v2)`

## 1. Main Metrics (`80` Paired Closed-Book Tasks: `50` Easy + `30` Medium)

| Group | Supervision Slice | Tacit Policy Pass Rate | Rubric (Overall) | Easy (n=50) | Medium (n=30) | Strict Pass@1 | DP Total (`DP_A` / `DP_B`) | Avg Steps | Step-Limit (`25`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **G0** | `Qwen3.5-9B` Zero-Shot | 53.54% (1383/2583) | 62.38% | 61.57% | 63.73% | 2.50% (2/80) | 0/56 (`0/28` / `0/28`) | 16.10 | 6 |
| **G1** | `codex/gpt-6.2-sol` Zero-Shot | 64.69% (1764/2727) | 72.36% | 59.91% | 93.12% | 40.00% (32/80) | 0/56 (`0/28` / `0/28`) | 7.94 | 0 |
| **G2_s42** | **D2** (`0/1,162` thoughts) | 62.32% (1659/2662) | 66.16% | 72.13% | 56.21% | 0.00% (0/80) | 0/56 (`0/28` / `0/28`) | 17.81 | 19 |
| **G3_s42** | **D3** (`1,102` causal post-hoc CoT) | 76.89% (2159/2808) | 79.62% | 85.02% | 70.61% | 7.50% (6/80) | 0/56 (`0/28` / `0/28`) | 19.14 | 15 |
| **G4_v2_s42** | **D1-v2** (`1,102` Lynx grounded policy CoT) | 82.18% (2365/2878) | 83.91% | 91.72% | 70.90% | 20.00% (16/80) | 17/56 (`0/28` / `17/28`) | 18.21 | 9 |

## 2. Paired Head-to-Head Comparisons (`10,000` Task-Cluster Bootstrap Replicates, `seed=42`)

| Comparison | Tacit Pooled Δ, pp (95% CI) | Tacit Task Sign (+ / - / p) | Rubric Δ, pp (95% CI) | Strict Pass@1 Δ, pp (95% CI) | Strict McNemar (+ / - / p) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **G4_v2_s42 vs G3_s42** | +5.29 [+0.95, +9.75] | +50 / -19 (p=0.0002444) | +4.30 [-0.13, +8.85] | +12.50 [+3.75, +21.25] | +12 / -2 (p=0.01294) |
| **G4_v2_s42 vs G2_s42** | +19.85 [+14.50, +25.40] | +64 / -12 (p=1.002e-09) | +17.76 [+12.73, +22.97] | +20.00 [+11.25, +28.75] | +16 / -0 (p=3.052e-05) |
| **G4_v2_s42 vs G0** | +28.63 [+22.56, +34.55] | +66 / -10 (p=2.96e-11) | +21.54 [+15.40, +27.59] | +17.50 [+8.75, +26.25] | +15 / -1 (p=0.0005188) |
| **G4_v2_s42 vs G1** | +17.49 [+7.18, +27.37] | +39 / -33 (p=0.556) | +11.55 [+2.00, +21.13] | -20.00 [-33.75, -6.25] | +10 / -26 (p=0.01133) |
| **G3_s42 vs G2_s42** | +14.57 [+8.52, +20.57] | +60 / -12 (p=8.055e-09) | +13.46 [+8.51, +18.49] | +7.50 [+2.50, +13.75] | +6 / -0 (p=0.03125) |

## 3. Pre-Registered Engineering Targets (`d1_v2_plan.md`)

- **tacit_at_least_80pct**: `PASS` (observed `82.18%`, target `>= 0.8000`)
- **tacit_beats_g3_by_3pp**: `PASS` (observed `5.29%`, target `>= +0.0300`)
- **rubric_at_least_82pct**: `PASS` (observed `83.91%`, target `>= 0.8200`)
- **rubric_beats_g3_by_2pp**: `PASS` (observed `4.30%`, target `>= +0.0200`)
- **downpayment_policy_at_least_28_of_56**: `FAIL` (observed `17/56 (DP_A=0/28, DP_B=17/28)`, target `>= 28/56 (exact 56 applicable)`)
- **step_limit_at_most_15_of_80**: `PASS` (observed `9`, target `<= 15`)
- **zero_infrastructure_errors**: `PASS` (observed `0`, target `== 0`)
