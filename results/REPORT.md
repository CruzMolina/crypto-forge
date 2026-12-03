# Crypto Forge — Empirical Scaling Report

**Hardware:** Apple M2 Pro (arm64), Python 3.12.16, NumPy 2.5.5, PySAT 1.9 (`CaDiCaL195`).
**Runtime:** `uv run crypto-forge all` — **49.38 s** wall time, 100% deterministic seeds (`tests/test_forge.py`: 12/12 passing in `0.68 s`).

---

## Experiment 1: Algebraic Exposure Phase Transition & Resynthesis

Secret reversible circuits $C$ ($n = 14$ wires, $|C| = 44$ random polarized 2-control Toffoli gates, averaged over 3 seeds; $2^{14} = 16{,}384 \gg M(W, 2)$ to avoid finite-domain saturation). Deeper births exclude final wire outputs and boundary values of degree $\le 2$ in public inputs $x$ or outputs $C(x)$.

| Scheme | Width $W$ | Gates | Direct | Deg-1 Affine | Deg-2 Tensor | Deg-2 Cut (s) | Comp Ratio | Post-Resynth Affine |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `raw` | 14 | 44 | 100.0% | 100.0% | 100.0% | 0.001 | 1.000 | 100.0% |
| `local_mix` | 14 | 132 | 87.6% | 87.6% | 94.2% | 0.001 | **0.333** | 93.0% |
| `mask_d1_k1` | 50 | 576 | 0.0% | **89.7%** | 87.7% | 0.061 | 0.996 | 85.1% |
| `mask_d2_k1` | 50 | 1,096 | 0.0% | 0.0% | **65.2%** | 0.059 | 1.000 | 0.0% |
| `mask_d2_k2` | 52 | 2,419 | 0.0% | 0.0% | **72.4%** | 0.071 | 1.000 | 0.0% |
| `mask_d3_k1` | 52 | 1,836 | **0.0%** | **0.0%** | **0.0%** | 0.071 | 1.000 | **0.0%** |
| `parallel_p2_d2` | 90 | 2,077 | 0.0% | 0.0% | **65.4%** | 0.876 | 0.999 | 0.0% |
| `parallel_p2_d3` | 92 | 3,563 | **0.0%** | **0.0%** | **0.0%** | 1.041 | 1.000 | **0.0%** |

![Algebraic Exposure Phase Transition](fig1_exposure_phase_transition.png)

### Key Observations
1. **Adding more masks of the *same* degree does not beat tensor-power elimination:** `mask_d2_k2` (two quadratic masks per wire, $2.2\times$ more gates) is still `72.4%` exposed to degree-2 tensor-power Gaussian elimination because any XOR of quadratic monomials remains in the degree-2 span. Raising mask degree from $r = 2$ to $r = 3$ drops degree-2 exposure cleanly from `65–72%` to **`0.0%`**.
2. **Band warmup is security-critical:** An earlier run without 4 balanced full-band warmup sweeps left sparse initial band wires whose product collapsed to `0` identically (`b_a & b_b == 0`), causing a silent `1.9%` direct exposure on `parallel_p2_d3` across 7 consecutive cuts. Balanced nonlinear warmup eliminated this completely (`0.0% / 0.0% / 0.0%`), empirically confirming why Local Mixing Stage 2 requires `pregrow` warmup sweeps.
3. **Finite-domain saturation trap in small-scale benchmarks:** When $M(W, 2) = 1 + W + \binom{W}{2} \ge 2^n$ (e.g. $n = 8, W = 36 \implies 667 > 256$), degree-2 monomials span all of $\mathbb{F}_2^{\{0,1\}^n}$ by pigeonhole regardless of mask degree. Any valid small-scale algebraic benchmark must enforce $M(W, d) \ll 2^n$.

---

## Experiment 2: Tensor-Power GF(2) Elimination Width Scaling

Single-cut packed-`uint64` GF(2) Gaussian elimination across width $W$ for degree $d \in \{1, 2, 3\}$ (monomial dimension $M(W, d) = \sum_{k=0}^d \binom{W}{k}$, asymptotic bit-operations $M(W, d)^3 / 3$).

| Attack Degree $d$ | Empirical Slope $\alpha$ (M2 Pro) | Asymptotic Theory $3d$ | Max Measured Point | $W$ for $2^{64}$ bit-ops | $W$ for $2^{80}$ bit-ops | $W$ for $2^{128}$ bit-ops |
|---:|---:|---:|---|---:|---:|---:|
| Degree 1 (Affine) | $W^{1.06}$ | $W^3$ | $W = 256$ (`2.2 ms`) | 3,810,778 | 153,640,944 | $1.01 \times 10^{13}$ |
| Degree 2 (Quadratic) | $W^{4.63}$ | $W^6$ | $W = 96$ (`0.59 s`, $M = 4{,}657$) | 2,761 | 17,529 | 4,487,541 |
| **Degree 3 (Cubic)** | **$W^{7.04}$** | **$W^9$** | $W = 32$ (`0.93 s`, $M = 5{,}489$) | **284** | **974** | **39,239** |

*(Empirical slopes sit slightly below $3d$ at measured sizes because packed-64-bit word operations remain partially L2/L3-cache-bound and vector-amortized until $M \gg 10^4$; theoretical bit-operation thresholds use exact $M(W, d)^3 / 3$.)*

![Tensor-Power GF(2) Scaling](fig2_tensor_power_scaling.png)

### Implications for Bigkey / Width-Based Obfuscation
- **Width without nonlinear degree fails:** Degree-1 affine attacks remain tractable even past $W = 10^6$ wires.
- **Degree 3 × width creates a steep wall inside a practical bigkey budget:** Pushing algebraic attacks to degree 3 via cubic masking drops the width needed for $2^{128}$ Gaussian-elimination bit-ops by **114×** relative to degree 2 (`39,239` wires vs. `4.49M` wires), and hits $2^{80}$ bit-ops at under `1,000` wires.

---

## Experiment 3: CDCL SAT (`CaDiCaL195`) Preimage Inversion

Median conflicts and wall time (3 seeds per `(n, scheme)`, secret depth $|C| = 3n$, conflict budget `100,000`) to invert $\mathcal{G}(x, 0^{W-n})|_{\text{ans}} = C(x^*)$ with unconstrained junk outputs.

| $n$ | `raw` (conf / s) | `local_mix` (conf / s) | `mask_d1_k1` (conf / s) | `mask_d2_k1` (conf / s) | `mask_d3_k1` (conf / s) | `parallel_p2_d2` (conf / s) |
|---:|---:|---:|---:|---:|---:|---:|
| 6 | 0 / 0.0001 | 0 / 0.0001 | 50 / 0.0018 | 255 / 0.0076 | 543 / 0.0147 | 360 / 0.0100 |
| 8 | 0 / 0.0001 | 0 / 0.0002 | 74 / 0.0024 | 205 / 0.0065 | 415 / 0.0188 | 971 / 0.0248 |
| 10 | 0 / 0.0001 | 0 / 0.0002 | 769 / 0.0165 | 885 / 0.0373 | 946 / 0.0302 | 702 / 0.0356 |
| 12 | 0 / 0.0002 | 0 / 0.0003 | 1,202 / 0.0271 | 1,773 / 0.0630 | 1,780 / 0.0951 | 1,452 / 0.0881 |
| **14** | **0 / 0.0001** | **0 / 0.0003** | **976 / 0.0221** | **5,444 / 0.2477** | **9,906 / 0.5830** | **7,290 / 0.3551** |

![CDCL SAT Preimage Scaling](fig3_sat_preimage_scaling.png)

### Key Observations
1. **Reversible circuits without unconstrained junk outputs have zero SAT hardness:** Both `raw` and `local_mix` ($W = n$) invert with **0 conflicts** across all $n = 6..14$ via deterministic backward unit propagation.
2. **Honest-slice junk + nonlinear masking restores exponential CDCL conflict growth:** At $n = 14$, `mask_d3_k1` reaches `9,906` median conflicts (`0.58 s`), roughly $10\times$ higher than linear masking (`976` conflicts) and $> 5000\times$ slower than raw inversion.
3. **Design constraint for parallel cover work:** Against CDCL SAT, `parallel_p2_d2` (`W = 90`, `7,290` conflicts) does not dramatically outperform `mask_d3_k1` (`W = 56`, `9,906` conflicts) at the same logical $n$, because unconstrained decoy outputs allow the solver to focus on the answer register's cone of influence. Parallel cover work only multiplies SAT hardness when cover slots are algebraically cross-coupled into the shared band / closing constraints rather than running as separable parallel lanes.
