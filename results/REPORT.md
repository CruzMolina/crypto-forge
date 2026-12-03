# Crypto Forge — Empirical Scaling Report

**Hardware:** Apple M2 Pro (arm64), Python 3.12.16, NumPy 2.5.5, PySAT 1.9 (`CaDiCaL195`).
**Verification:** `tests/` — **28/28 passing** in `~3.5 s`, 100% deterministic seeds (Exp 1–3: `49.4 s`; Exp 4A–B: `343.1 s`; Exp 4C: `163.0 s`).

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

---

## Experiment 4: Active-Wire Local-Window & Dependency-Cone Cubic Attack (Testing "Security from Width")

Global degree-3 tensor-power elimination scales as $O(W^9)$ (Experiment 2), making global cuts infeasible past $W \approx 48$. A realistic adversary, however, does not eliminate over all $W$ wires: they slide a local window $G[\text{start}:\text{end}]$ ($L = 44$ gates) across compiled fires (detected black-box by repeated writes to a target wire) and run degree-3 GF(2) elimination on either:
- **Naive active-wire window (`window`):** all $k_{\text{win}}$ wires touched inside $G[\text{start}:\text{end}]$, or
- **Backward dependency cone (`cone`):** for each repeatedly written target $t$ in $G[\text{start}:\text{end}]$, scan backwards and keep only the $k_{\text{cone}} \le k_{\text{win}}$ wires in $t$'s local dataflow cone.

All runs use $n = 16$ logical inputs ($2^{16} = 65{,}536 \gg M(k_{\max}, 3) = 2{,}325$ at attacker budget $k_{\max} = 24$, preventing finite-domain saturation), $|C| = 36$ secret gates, and 3 deterministic seeds. Every recovered birth is re-verified on 256 independent validation inputs.

### Experiment 4A: The Width Illusion (`mask_d3_k1`, $W \in \{64, 96, 128, 192, 256\}$)

| Global Width $W$ | Global $M(W, 3)$ | Naive $k_{\text{win}}$ / Rec | Cone $k_{\text{cone}}$ | Local $M(k_{\text{cone}}, 3)$ | Monomial Reduction | **Cone Recovery** | **Cone Wall Time** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `64` | `43,745` | `26.7` / `35.4%` | `18.3` | `1,057` | `43.0×` | **`51.2%`** | `8.77 s` |
| `96` | `147,537` | `31.0` / `0.0%` | `16.0` | `697` | `211.7×` | **`48.1%`** | `5.86 s` |
| `128` | `349,633` | `33.3` / `0.0%` | `16.5` | `742` | `474.2×` | **`42.1%`** | `5.45 s` |
| `192` | `1,179,809` | `33.7` / `0.0%` | `16.7` | `788` | `1,507.3×` | **`48.1%`** | `5.63 s` |
| **`256`** | **`2,796,417`** | `34.3` / `0.0%` | **`16.7`** | **`788`** | **`3,572.7×`** | **`42.1%`** | **`4.87 s`** |

### Experiment 4B: Parallel Cover Work ($P = 4$, deg-3 masks) — Interleaving vs. Cross-Slot Coupling

| Construction | Width $W$ | Gates (Overhead) | Naive $k_{\text{win}}$ / Rec | Cone $k_{\text{cone}}$ (`p90`) | Cones $> k_{\max}$ | **Cone Recovery** | **Cone Wall Time** |
|---|---:|---:|---:|---:|---:|---:|---:|
| `whole_fire` | `130` | `5,466` (`151.8×`) | `24.0` / `22.6%` | `18.5` (`19.7`) | `0.2%` | **`35.4%`** | `8.48 s` |
| `unit_uncoupled` | `144` | `5,609` (`155.8×`) | `34.7` / `0.0%` | **`11.7`** (`12.3`) | `0.0%` | **`12.8%`** | **`2.00 s`** |
| `unit_coupled_c1` | `130` | `6,033` (`167.6×`) | `36.5` / `0.0%` | `18.3` (`19.2`) | `1.5%` | `21.9%` | `11.65 s` |
| `unit_coupled_c2` | `130` | `6,637` (`184.4×`) | `40.7` / `0.0%` | `19.8` (`20.3`) | `3.1%` | **`3.0%`** | `13.36 s` |
| `unit_coupled_c4` | `130` | `7,794` (`216.5×`) | `45.8` / `0.0%` | `20.0` (`21.0`) | `4.4%` | `6.7%` | `14.51 s` |
| `unit_coupled_c6` | `130` | `8,937` (`248.3×`) | `48.3` / `0.0%` | **`21.0`** (`22.0`) | `5.0%` | `7.4%` | `16.74 s` |

### Experiment 4C: Closing the Tail? Two-Phase Interleaved Mask Rotation vs. $K = 2$ Multi-Mask (`3 seeds`, $n = 16$, $k_{\max} = 24$)

| Construction | $P$ | $K$ | Rotation `r` | Width $W$ | Gates (Overhead) | Naive $k_{\text{win}}$ / Rec | Cone $k_{\text{cone}}$ (`p90`) | **Cone Recovery** | **Cone Wall Time** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `unit_coupled_c2` *(4B ref)* | 4 | 1 | `0` (static) | `130` | `6,637` (`184.4×`) | `40.7` / `0.0%` | `19.8` (`20.3`) | **`3.0%`** | `13.36 s` |
| `coupled_c2_k1_r6` | 4 | 1 | `6` | `130` | `10,458` (`290.5×`) | `44.0` / `0.0%` | **`17.5`** (`19.7`) | **`16.5%`** | `9.44 s` |
| `d3_k2_p1` | 1 | 2 | `0` (static) | `68` | `3,984` (`110.7×`) | `24.7` / `36.0%` | `20.0` (`22.3`) | **`38.4%`** | `11.08 s` |
| `coupled_c2_k2_r0` | 4 | 2 | `0` (static) | `130` | `16,948` (`470.8×`) | `36.8` / `0.0%` | `20.3` (`22.3`) | **`3.7%`** | `14.86 s` |
| `coupled_c2_k2_r6` | 4 | 2 | `6` | `130` | `24,638` (`684.4×`) | `39.8` / `0.0%` | `18.2` (`20.3`) | **`0.0%`** | `11.21 s` |

![Active-Wire Local-Window & Dependency-Cone Scaling](fig4_local_window_vs_width.png)

### Key Takeaways for Width-Based Obfuscation
1. **The Width Paradox (Exp 4A):** Increasing global width $4\times$ ($W = 64 \to 256$) inflates global degree-3 monomials by $64\times$ ($43.7\text{k} \to 2.80\text{M}$, or $>2.6 \times 10^5\times$ more global bit-ops) and defeats naive sliding-window attacks ($35.4\% \to 0.0\%$), **yet makes the backward dependency-cone cubic attack $1.8\times$ *faster* (`8.77 s` $\to$ `4.87 s`) while still recovering `42.1–51.2%` of hidden births** ($3{,}573\times$ monomial reduction at $W = 256$). Wider random helper pools reduce accidental wire collisions between adjacent fires, isolating each fire's dependency cone at $k_{\text{cone}} \approx 16.5$ independent of $W$.
2. **Uncoupled interleaving fools naive windows while *shrinking* dependency cones (Exp 4B):** Interleaving atomic MCT units across $P = 4$ disjoint-helper slots (`unit_uncoupled`) raises $k_{\text{win}}$ from `24.0` to `34.7` (driving naive window recovery to `0.0%`), but splits each slot's units across windows so $k_{\text{cone}}$ drops from `18.5` down to **`11.7`** — speeding up cone elimination $4.2\times$ (`8.48 s` $\to$ `2.00 s`, still `12.8%` recovery).
3. **Shared-helper cross-slot coupling cuts recovery ~10×, and beats static $K = 2$ masks on cost (Exp 4B & 4C):** Sharing one dirty-helper pool across $P = 4$ slots plus `c = 2` cross-slot nonlinear coupling gates per unit (`unit_coupled_c2`) raises $k_{\text{cone}}$ from `11.7` to `19.8–21.0`, slows cone attacks $6.7–8.4\times$, and slashes recovery from `35.4%` down to **`3.0%`** at `184×` gate overhead. Static $K = 2$ without rotation (`coupled_c2_k2_r0`, `471×` overhead) achieves `3.7%` (no better than `K = 1` at $2.5\times$ the gates), and isolated `d3_k2_p1` is still `38.4%` exposed.
4. **The Mask-Rotation Trap at $K = 1$ vs. Shuffled Multi-Mask Separation at $K = 2$ (Exp 4C):** Even with **two-phase cross-slot shuffled rotation** (applying all new masks in random cross-slot order with `c = 2` coupling gates, then removing all old masks in random cross-slot order), rotating a **single** mask (`coupled_c2_k1_r6`, `291×` overhead) **backfires $5.5\times$** (`3.0%` $\to$ **`16.5%`**, shrinking $k_{\text{cone}}$ from `19.8` to `17.5`; unshuffled per-wire rotation is even worse at `27.9%` / $9.3\times$). Why: each isolated `w ^= prod(m_old)` refresh unit touches only `{w, m_old, 1 helper}` (5 wires), handing the cone slicer `w`'s complete mask in one compact gadget. By contrast, at **$K = 2$** (`coupled_c2_k2_r6`), shuffling all `2 * P * n = 128` refresh units per phase separates `m_1` and `m_2` of the same wire across $\sim 1{,}000$ gates, so no 44-gate local cone sees both masks simultaneously — driving recovery to **`0.0%` across all 3 seeds**, at a steep **`684.4×` gate overhead** (`24,638` gates).

---

## Scope, Methodology & Threat-Model Caveats

To avoid overstating what these benchmarks prove:
- **Exposure census vs. full blind deobfuscation:** In Attacks 1, 2, and 5, window selection and backward dependency-cone slicing (`_select_candidate_windows`, `extract_target_backward_cones`) are **100% black-box** (using only the published gate list $\mathcal{G}$). The recovery metric then checks whether known deeper internal births of $C$ lie in the degree-$d$ $\mathbb{F}_2$-span of those black-box-selected wires (matching Local Mixing §1.3's exposure census). Positive recovery proves a concrete algebraic distinguisher / information leak within a $k_{\text{cone}}$-wire cubic basis, rather than full end-to-end blind circuit reconstruction. Conversely, `0.0%` recovery means no deeper birth was exposed to *this* degree-3 `L=44, k_max=24` cone attacker — not a proof of iO security against larger windows, degree-4 attacks, or global structural analysis.
- **Zero false positives:** Every discovered $\mathbb{F}_2$ linear combination is overdetermined on training samples ($S \ge M(k_{\max}, d) + 128$) and re-verified on `256` independent validation inputs ($< 2^{-256}$ spurious hit rate), with explicit finite-domain saturation guards ($M(k_{\max}, d) \ll 2^n$).
- **Small-scale empirical regime:** Benchmarks run at $n \in \{14, 16\}$ logical wires, $|C| \in \{36, 44\}$ secret gates, and 3 deterministic seeds per configuration. Asymptotic constants may shift at cryptographic widths ($W \sim 10^3\text{–}10^5$), though the structural mechanisms (cone isolation vs. cross-slot helper entanglement vs. single-mask refresh side-channels) are width-independent.
