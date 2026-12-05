# Crypto Forge — Empirical Scaling Report

**Hardware:** Apple M2 Pro (arm64), Python 3.12.16, NumPy 2.5.5, PySAT 1.9 (`CaDiCaL195`).
**Verification:** `tests/` — **29/29 passing** in `~3.5 s`, 100% deterministic seeds (Exp 1–3: `49.4 s`; Exp 4A–B: `343.1 s`; Exp 4C: `163.0 s`; Exp 4D 6-worker parallel: `449.9 s`).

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

### Experiment 4A: The Width Illusion (`mask_d3_k1`, $W \in \{64, 96, 128, 192, 256\}$, 3 seeds, $N = 31$ births)

| Global Width $W$ | Global $M(W, 3)$ | Naive $k_{\text{win}}$ / Rec | Cone $k_{\text{cone}}$ | Local $M(k_{\text{cone}}, 3)$ | Monomial Reduction | **Cone Recovery (`x/N`)** | **Cone Wall Time** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| `64` | `43,745` | `26.7` / `35.4%` | `18.3` | `1,057` | `43.0×` | **`16/31` (`51.6%`)** | `8.77 s` |
| `96` | `147,537` | `31.0` / `0.0%` | `16.0` | `697` | `211.7×` | **`15/31` (`48.4%`)** | `5.86 s` |
| `128` | `349,633` | `33.3` / `0.0%` | `16.5` | `742` | `474.2×` | **`13/31` (`41.9%`)** | `5.45 s` |
| `192` | `1,179,809` | `33.7` / `0.0%` | `16.7` | `788` | `1,507.3×` | **`15/31` (`48.4%`)** | `5.63 s` |
| **`256`** | **`2,796,417`** | `34.3` / `0.0%` | **`16.7`** | **`788`** | **`3,572.7×`** | **`13/31` (`41.9%`)** | **`4.87 s`** |

### Experiment 4B & 4C: Fixed-Budget Scan (`max_windows = 60`, $L = 44$, 3 seeds, $N = 31$ births) — *and Why Fixed Caps Mislead*

| Construction | $P$ | $K$ | Rot `r` | Width $W$ | Gates (Overhead) | Naive $k_{\text{win}}$ / Rec | Cone $k_{\text{cone}}$ (`p90`) | **Cone Rec (`x/N`, capped)** | Wall Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `whole_fire` | 4 | 1 | `0` | `130` | `5,466` (`151.8×`) | `24.0` / `22.6%` | `18.5` (`19.7`) | **`11/31` (`35.5%`)** | `8.48 s` |
| `unit_uncoupled` | 4 | 1 | `0` | `144` | `5,609` (`155.8×`) | `34.7` / `0.0%` | **`11.7`** (`12.3`) | **`4/31` (`12.9%`)** | **`2.00 s`** |
| `unit_coupled_c1` | 4 | 1 | `0` | `130` | `6,033` (`167.6×`) | `36.5` / `0.0%` | `18.3` (`19.2`) | `7/31` (`22.6%`) | `11.65 s` |
| `unit_coupled_c2` | 4 | 1 | `0` | `130` | `6,637` (`184.4×`) | `40.7` / `0.0%` | `19.8` (`20.3`) | `1/31` (`3.2%`)* | `13.36 s` |
| `unit_coupled_c4` | 4 | 1 | `0` | `130` | `7,794` (`216.5×`) | `45.8` / `0.0%` | `20.0` (`21.0`) | `2/31` (`6.5%`)* | `14.51 s` |
| `unit_coupled_c6` | 4 | 1 | `0` | `130` | `8,937` (`248.3×`) | `48.3` / `0.0%` | `21.0` (`22.0`) | `2/31` (`6.5%`)* | `16.74 s` |
| `d3_k2_p1` | 1 | 2 | `0` | `68` | `3,984` (`110.7×`) | `24.7` / `36.0%` | `20.0` (`22.3`) | **`12/31` (`38.7%`)** | `11.08 s` |
| `coupled_c2_k1_r6` | 4 | 1 | `6` | `130` | `10,458` (`290.5×`) | `44.0` / `0.0%` | **`17.5`** (`19.7`) | **`5/31` (`16.1%`)** | `9.44 s` |
| `coupled_c2_k2_r0` | 4 | 2 | `0` | `130` | `16,948` (`470.8×`) | `36.8` / `0.0%` | `20.3` (`22.3`) | `1/31` (`3.2%`)* | `14.86 s` |
| `coupled_c2_k2_r6` | 4 | 2 | `6` | `130` | `24,638` (`684.4×`) | `39.8` / `0.0%` | `18.2` (`20.3`) | `0/31` (`0.0%`)* | `11.21 s` |

*\*Critical methodological warning:* Under fixed `max_windows = 60` and fixed `L = 44`, longer circuits are scanned much more sparsely (`~40%` of `unit_coupled_c2`, only `~10.7%` of `coupled_c2_k2_r6`), and `0/31` vs `1/31` is a 1-birth difference. **Experiment 4D removes both confounders.**

### Experiment 4D: Uncapped 100%-Coverage & Adaptive-Window Stress Test (`max_windows = None`, `stride = L`, 6 seeds, $N = 54$ births, $k_{\max} = 24$)

| Construction (Overhead) | Window $L$ | Windows Scanned | Circuit Coverage | Cone $k_{\text{cone}}$ (`p90`) | Cones $> k_{\max}$ | **Cone Recovery (`x/54`)** | Seeds Broken | Wall Time |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `unit_coupled_c2` (`184×`) | `44` | `143.7` | `95.4%` | `19.2` (`21.5`) | `4.0%` | **`14/54` (`25.9%`)** | `6/6` | `31.66 s` |
| `unit_coupled_c2` (`184×`) | **`96`** | `68.5` | `99.3%` | `38.2` (`41.3`) | `77.5%` | **`18/54` (`33.3%`)** | **`6/6`** | **`8.93 s`** |
| `unit_coupled_c2` (`184×`) | `160` | `41.0` | `99.0%` | `55.2` (`59.0`) | `95.7%` | `0/54` (`0.0%`) | `0/6` | `0.71 s` |
| `coupled_c2_k1_r6` (`291×`) | `44` | `231.3` | `97.4%` | **`17.2`** (`19.8`) | `2.5%` | **`15/54` (`27.8%`)** | **`6/6`** | `37.79 s` |
| `coupled_c2_k1_r6` (`291×`) | **`96`** | `108.0` | `99.2%` | `35.8` (`39.8`) | **`65.3%`** | **`14/54` (`25.9%`)** | **`6/6`** | `27.78 s` |
| `coupled_c2_k1_r6` (`291×`) | `160` | `65.0` | `99.5%` | `55.5` (`59.4`) | `97.2%` | `0/54` (`0.0%`) | `0/6` | `0.69 s` |
| `coupled_c2_k2_r0` (`471×`) | `44` | `379.3` | `98.5%` | `20.0` (`22.0`) | `4.1%` | `3/54` (`5.6%`) | `2/6` | `92.13 s` |
| `coupled_c2_k2_r0` (`471×`) | **`96`** | `176.2` | `99.8%` | `37.8` (`40.2`) | `82.4%` | **`13/54` (`24.1%`)** | **`5/6`** | **`22.05 s`** |
| `coupled_c2_k2_r0` (`471×`) | `160` | `105.5` | `99.6%` | `53.4` (`55.8`) | `95.7%` | `0/54` (`0.0%`) | `0/6` | `1.93 s` |
| `coupled_c2_k2_r6` (`684×`) | `44` | `554.0` | `98.8%` | `18.2` (`20.8`) | `2.8%` | `2/54` (`3.7%`) | `2/6` | `106.72 s` |
| `coupled_c2_k2_r6` (`684×`) | **`96`** | `256.3` | `99.8%` | `36.0` (`38.8`) | **`70.2%`** | **`9/54` (`16.7%`)** | **`6/6`** | `56.62 s` |
| `coupled_c2_k2_r6` (`684×`) | `160` | `153.7` | `99.7%` | `52.7` (`56.3`) | `97.0%` | `1/54` (`1.9%`) | `1/6` | `2.18 s` |

![Active-Wire Local-Window & Dependency-Cone Scaling](fig4_local_window_vs_width.png)

### Key Takeaways for Width-Based Obfuscation
1. **The Width Paradox (Exp 4A):** Increasing global width $4\times$ ($W = 64 \to 256$) inflates global degree-3 monomials by $64\times$ ($43.7\text{k} \to 2.80\text{M}$, or $>2.6 \times 10^5\times$ more global bit-ops) and defeats naive sliding-window attacks ($35.4\% \to 0.0\%$), **yet makes the backward dependency-cone cubic attack $1.8\times$ *faster* (`8.77 s` $\to$ `4.87 s`) while still recovering `13–16/31` (`41.9–51.6%`) of hidden births** ($3{,}573\times$ monomial reduction at $W = 256$). Wider random helper pools reduce accidental inter-fire collisions, pinning $k_{\text{cone}} \approx 16.5$ independent of $W$.
2. **Uncoupled interleaving fools naive windows while *shrinking* dependency cones (Exp 4B):** Interleaving atomic MCT units across $P = 4$ disjoint-helper slots (`unit_uncoupled`) raises $k_{\text{win}}$ from `24.0` to `34.7` (driving naive window recovery to `0.0%`), but splits each slot's units across windows so $k_{\text{cone}}$ drops from `18.5` down to **`11.7`** — speeding up cone elimination $4.2\times$ (`8.48 s` $\to$ `2.00 s`, `4/31` recovery).
3. **Adaptive-window full scanning breaks EVERY random-coupled construction via the small-cone tail (Exp 4D — falsifying the capped `0–3%` illusion):** Under a capped short window (`max_windows = 60, L = 44`), `unit_coupled_c2` (`1/31`) and `coupled_c2_k2_r6` (`0/31`) appeared nearly airtight. Removing the window cap (`95.4–99.8%` full-circuit coverage across 6 seeds, $N = 54$ births) and sweeping $L \in \{44, 96, 160\}$ reveals a **Goldilocks window at $L = 96$**:
   - At $L = 96$, **`65–82%` of cones exceed $k_{\max} = 24$** (median $k_{\text{cone}} \approx 36\text{–}38$), which lets the attacker skip most windows in microseconds — **yet the remaining `18–35%` lower tail of smaller cones ($k \le 24$) breaks every single construction across nearly every seed**:
     - `unit_coupled_c2` (`184×` gates): **`18/54` (`33.3%`, 6/6 seeds)** in **`8.93 s`**!
     - `coupled_c2_k1_r6` (`291×` gates): **`15/54` (`27.8%`, 6/6 seeds)** at $L = 44$ and **`14/54` (`25.9%`, 6/6 seeds)** at $L = 96$.
     - `coupled_c2_k2_r0` (`471×` gates): **`13/54` (`24.1%`, 5/6 seeds)** in **`22.05 s`** ($4.3\times$ higher than $L = 44$).
     - `coupled_c2_k2_r6` (`684×` gates): **`9/54` (`16.7%`, 6/6 seeds)** in **`56.62 s`** — not a single seed survived!
4. **Why random coupling & per-wire mask rotation fail — and the exact construction requirement:**
   - **Per-wire mask rotation degrades cone expansion:** Even with two-phase cross-slot shuffled rotation (`r = 6`), adding refresh gadgets *shrinks* $k_{\text{cone}}$ (`19.2 → 17.2` at $L = 44$) and *reduces* the fraction of cones exceeding $k_{\max}$ at $L = 96$ (`77.5% → 65.3%` for $K = 1$; `82.4% → 70.2%` for $K = 2$), because isolated `w ^= prod(m)` units touch only 5 wires.
   - **Median cone width is a mirage; worst-case *minimum* cone expansion is security.** Random cross-slot helper coupling pushes the *median* cone to `38` wires at $L = 96$, yet leaves an `18–35%` tail of $\le 24$-wire cones that leaks `17–33%` of hidden births.

---

## Experiment 5: Deterministic Cayley-Expander Mixing & Why Dirty-Ancilla Mixing Alone Cannot Close the Tail

To test whether replacing random helper coupling (`unit_coupled`) with **deterministic worst-case expander mixing** on the shared dirty-helper bank (`unit_expander`, `_ExpanderMixer`) closes the small-cone tail, we built a deterministic Cayley-expander scheduler on a compact $m = 8$ shared dirty-helper bank (`growing`), where every $m = 8$ coupling gates touches every helper wire once (zero coupon-collector holes), couples it to an odd coprime Cayley neighbor (`hops ∈ {1, 3, 5, 7}`, diameter 2 on $\mathbb{Z}_8$), and injects a distinct external wire from `slot_data ∪ serving` via a coprime stride (zero birthday collisions).

We evaluated 4 expander configurations on the **exact same 6 secret circuits as Exp 4D** ($n = 16$, $|C| = 36$, $N = 54$ deeper births, uncapped `max_windows = None`, $L \in \{44, 96, 160\}$, $k_{\max} = 24$), under both non-overlapping `stride = L` (**Exp 5A**, apples-to-apples with Exp 4D) and a $2\times$ denser overlapping `stride = L/2` scan (**Exp 5B**):

### Experiment 5A (`stride = L`, apples-to-apples with Exp 4D) & 5B (`stride = L/2`, overlapping)

| Construction (`P=4, K=1`) | Gates (Overhead) | $L$ | `min_k` (5A / 5B) | Med $k_{\text{cone}}$ (5A) | Cones $> k_{\max}$ (5A) | **Exp 5A `stride=L` (`x/54`, seeds)** | **Exp 5B `stride=L/2` (`x/54`, seeds)** |
|---|---:|---:|---:|---:|---:|---:|---:|
| `expander_e2_k1_r0` (vs `unit_coupled_c2`) | `6,620` (`184×`) | `44` | `5 / 5` | `22.7` | `9.6%` | `13/54` (`24.1%`, 6/6) | **`23/54` (`42.6%`, 6/6)** |
| `expander_e2_k1_r0` | `6,620` (`184×`) | `96` | `7 / 7` | `38.9` | **`87.6%`** | **`8/54` (`14.8%`, 3/6)** | `10/54` (`18.5%`, 4/6) |
| `expander_e2_k1_r0` | `6,620` (`184×`) | `160` | `11 / 7` | `53.2` | `97.3%` | `0/54` (`0.0%`, 0/6) | `1/54` (`1.9%`, 1/6) |
| `expander_e3_k1_r0` | `7,196` (`200×`) | `44` | `5 / 5` | `24.3` | `18.0%` | `11/54` (`20.4%`, 5/6) | **`15/54` (`27.8%`, 5/6)** |
| `expander_e3_k1_r0` | `7,196` (`200×`) | `96` | `8 / 5` | `43.0` | **`90.1%`** | **`7/54` (`13.0%`, 2/6)** | `7/54` (`13.0%`, 2/6) |
| `expander_e3_k1_r0` | `7,196` (`200×`) | `160` | `9 / 9` | `60.2` | `96.6%` | `0/54` (`0.0%`, 0/6) | `0/54` (`0.0%`, 0/6) |
| `expander_e4_k1_r0` | `7,772` (`216×`) | `44` | `5 / 5` | `26.2` | `28.7%` | `6/54` (`11.1%`, 5/6) | **`12/54` (`22.2%`, 5/6)** |
| `expander_e4_k1_r0` | `7,772` (`216×`) | `96` | `8 / 7` | `46.8` | **`90.4%`** | `8/54` (`14.8%`, 3/6) | `8/54` (`14.8%`, 3/6) |
| `expander_e4_k1_r0` | `7,772` (`216×`) | `160` | `9 / 7` | `66.6` | `97.2%` | `0/54` (`0.0%`, 0/6) | `0/54` (`0.0%`, 0/6) |
| `expander_e3_k1_r6` (`r=6` rot) | `11,676` (`324×`) | `44` | `5 / 5` | `24.8` | `22.5%` | `7/54` (`13.0%`, 5/6) | **`15/54` (`27.8%`, 6/6)** |
| `expander_e3_k1_r6` (`r=6` rot) | `11,676` (`324×`) | `96` | `7 / 7` | `46.5` | **`93.6%`** | **`14/54` (`25.9%`, 5/6)** | **`15/54` (`27.8%`, 6/6)** |
| `expander_e3_k1_r6` (`r=6` rot) | `11,676` (`324×`) | `160` | `8 / 8` | `65.2` | `97.6%` | `0/54` (`0.0%`, 0/6) | `0/54` (`0.0%`, 0/6) |

![Deterministic Expander Mixing vs. Random Coupling](fig5_expander_vs_random_cones.png)

### Key Findings from Experiment 5
1. **Controlled ablation confirms expander scheduling strictly beats random coupling at identical gate count:** Comparing `unit_coupled_c2` (`6,637` gates, `184×`) against `expander_e2_k1_r0` (`6,620` gates, `184×`) at $L = 96$ (`stride = L`), deterministic Cayley-expander mixing raises cone overflow from **`77.5% → 87.6%`** (`90.4%` at `e = 4`) and cuts recovery **more than in half** (`18/54 = 33.3%, 6/6` → `8/54 = 14.8%, 3/6`, and `7/54 = 13.0%, 2/6` at `e = 3`).
2. **Yet `min_k` stays pinned at `5` across EVERY expander configuration — exposing a deeper structural obstruction:** Even with `90.4–93.6%` of cones exceeding $k_{\max} = 24$ at $L = 96$, the overlapping `stride = L/2` attacker still recovers **`12/54` (`22.2%`, 5/6 seeds) to `23/54` (`42.6%`, 6/6 seeds)** at $L = 44$. Direct inspection of the surviving small cones (`≤ 24` wires) reveals the exact mechanism:
   - **Left-boundary window truncation + read-only `serving` masks:** Every fire-region small cone still touches `growing` (0 bypasses out of 1,181 cones at $L=44$ and 68 cones at $L=96$ on `expander_e4_k1_r0`, seed 101). Instead, because `extract_target_backward_cones` scans backwards from `end` and stops at `start`, the first 1–2 MCT units immediately after any window's left edge `start` see **zero preceding expander gates inside `[start, end)`**, pinning `min_k = 5–11` regardless of how aggressively `growing` is mixed. Because the `serving` mask wires in that truncated cone are never mutated during fires, they still unmask the target wire at the evaluation cut `end`.
   - **Why halving the stride doubles recovery:** Cutting `stride` from $L$ to $L/2$ creates **$2\times$ as many left-edge `start` cuts**, landing twice as many real-slot fires right at a window boundary — boosting $L = 44$ recovery by **+36% to +100%** across every single expander configuration (`13/54 → 23/54` at `e = 2`, `6/54 → 12/54` at `e = 4`, `7/54 → 15/54` at `r = 6`) and confirming Exp 4D was a conservative lower bound.
   - **Per-wire rotation still hurts under expander mixing:** Adding `r = 6` rotation (`expander_e3_k1_r6`, `324×`) **doubles** $L = 96$ recovery from `7/54 (13.0%, 2/6)` back up to **`14/54 (25.9%, 5/6)`** (`15/54 = 27.8%, 6/6` under `stride = L/2`).
3. **Refined construction requirement:** Mixing *only* the dirty-helper ancilla bank (`growing`) can never eliminate left-boundary cone truncation while the `serving` masks and active `data` carriers remain locally unmaskable. Closing the `min_k` floor requires **full-carrier reversible mixing** — where the active data and mask wires themselves undergo deterministic wide diffusion between logical fires (e.g., an encrypted/homomorphic state permutation or reversible expander layer over `data ∪ serving`), not merely ancilla-only mixing.

---

## Experiment 6: Additive $t$-Share Carrier Diffusion, the Pre-Fire Input Artifact, and Adaptive Pair-Cone Slicing

Experiment 5 proved that deterministic Cayley-expander mixing over the dirty-helper bank (`growing`) alone cannot close the small-cone tail because of left-boundary window truncation and static carriers. To test whether **active carrier diffusion** (`obfuscate_shared_expander`, keeping mask degree fixed at $r = 3$, $K = 1$, $P = 4$) closes that tail without increasing mask degree, we built a reversible **2-share additive carrier encoding** paired with deterministic expander refreshes:

$$v_{s,i} = d^{(0)}_{s,i} \oplus d^{(1)}_{s,i} \oplus \prod_{w \in M_{s,i}} w \qquad (M_{s,i} \subset \text{serving},\; |M_{s,i}| = 3).$$

Each logical Toffoli expands across the two additive shares and degree-3 mask (distributing writes across both target shares $d^{(0)}_{s,t}, d^{(1)}_{s,t}$). After every interleaved atomic unit and `e = 3` Cayley-expander steps on `growing`, `share_refresh_per_unit` (`sr`) emits symmetric **paired share-refreshes** ($d^{(0)} \leftarrow d^{(0)} \oplus g_1 g_2,\; d^{(1)} \leftarrow d^{(1)} \oplus g_1 g_2$, preserving $d^{(0)} \oplus d^{(1)}$ identically):
- `sr = 0` (`shared_t2_e3_sr0`, `347×`): $t = 2$ additive sharing + `growing`-only Cayley expander (no carrier refresh).
- `sr = 1` (`shared_t2_e3_sr1`, `419×`): adds one post-unit paired refresh on the just-written target carrier `(s, target)` driven by the two most recently Cayley-mixed `growing` wires (chaining backward cones from `end` directly into the expander).
- `sr = 2` (`shared_t2_e3_sr2`, `491×`): adds a second background paired refresh cycling over all $P \cdot n$ non-control carriers via a coprime stride.

### Methodological Audit Catch: Eliminating Pre-Fire Raw-Input Degree-3 Artifacts (`exclude_input_degree = 3`)

Direct forensic inspection of the winning $L = 96$ cones in our initial Experiment 6 run uncovered a subtle benchmark artifact in `filter_deeper_births`: filtering only births of degree $\le 2$ in the raw public input $x$ left **`21/54` births that are already degree-3 polynomials of $x$ itself**. A degree-3 attacker scanning the pre-fire band-seeding window `[0, 96)` — where raw input wires `0..15` have not yet been scrambled — recovers those raw-input degree-3 births with zero carrier wires (`shares = []`) before a single gate of $C$ executes.

Adding `exclude_input_degree = 3` isolates the **`N = 33` strictly `degree ≥ 4` internal births** across the exact same 6 secret circuits (`seeds = 101..606`, $n = 16$, $|C| = 36$), guaranteeing every recovery is a genuine break of the obfuscated circuit's internal state.

### Experiment 6A (`mode = "cone"`, `stride = L/2`) & 6B (`mode = "pair_cone"`, `stride = L/2`) on Strict `deg ≥ 4` Births (`N = 33`)

To avoid gaming single-target cone extraction, **Experiment 6B** upgrades the adversary to an adaptive **pair-merged cone attacker (`mode = "pair_cone"`)** that explicitly tests pairwise unions $\text{cone}(t_1) \cup \text{cone}(t_2)$ up to $k_{\max} = 24$ inside each window to reunite split 2-share carriers $(d^{(0)}, d^{(1)})$.

| Construction (`P = 4`, deg-3 mask) | Gates (Overhead) | $L$ | `min_k` (6A) | Cones $> k_{\max}$ (6A) | **Exp 6A `cone` (`stride=L/2`, `x/33`, seeds)** | **Exp 6B `pair_cone` (`stride=L/2`, `x/33`, seeds)** |
|---|---:|---:|---:|---:|---:|---:|
| `unit_coupled_c2` (Exp 4D random) | `6,620` (`184×`) | `44` | `5` | `4.2%` | **`9/33` (`27.3%`, 5/6)** | — |
| `unit_coupled_c2` | `6,620` (`184×`) | `96` | `5` | `79.3%` | **`4/33` (`12.1%`, 3/6)** | — |
| `unit_coupled_c2` | `6,620` (`184×`) | `160` | `7` | `95.4%` | `0/33` (`0.0%`, 0/6) | — |
| `coupled_c2_k2_r6` (Exp 4D max random) | `24,645` (`685×`) | `44` | `5` | `2.8%` | **`2/33` (`6.1%`, 2/6)** | — |
| `coupled_c2_k2_r6` | `24,645` (`685×`) | `96` | `5` | `70.5%` | **`2/33` (`6.1%`, 2/6)** | — |
| `coupled_c2_k2_r6` | `24,645` (`685×`) | `160` | `5` | `97.2%` | `0/33` (`0.0%`, 0/6) | — |
| `expander_e3_k1_r0` (Exp 5B `growing`-only) | `7,196` (`200×`) | `44` | `5` | `17.7%` | **`7/33` (`21.2%`, 4/6)** | — |
| `expander_e3_k1_r0` | `7,196` (`200×`) | `96` | `5` | `90.3%` | `0/33` (`0.0%`, 0/6) | **`6/33` (`18.2%`, 4/6)** |
| `expander_e3_k1_r0` | `7,196` (`200×`) | `160` | `9` | `96.3%` | `0/33` (`0.0%`, 0/6) | **`4/33` (`12.1%`, 3/6)** |
| `shared_t2_e3_sr0` ($t=2$, no refresh) | `12,483` (`347×`) | `44` | `5` | `26.2%` | `1/33` (`3.0%`, 1/6) | — |
| `shared_t2_e3_sr0` | `12,483` (`347×`) | `96` | `5` | `91.2%` | `0/33` (`0.0%`, 0/6) | **`4/33` (`12.1%`, 3/6)** |
| `shared_t2_e3_sr0` | `12,483` (`347×`) | `160` | `5` | `95.5%` | `0/33` (`0.0%`, 0/6) | **`4/33` (`12.1%`, 3/6)** |
| `shared_t2_e3_sr1` ($t=2$ + target refresh) | `15,081` (`419×`) | `44` | `5` | `23.0%` | `2/33` (`6.1%`, 2/6) | — |
| `shared_t2_e3_sr1` | `15,081` (`419×`) | `96` | `7` | `93.7%` | `0/33` (`0.0%`, 0/6) | `1/33` (`3.0%`, 1/6) |
| `shared_t2_e3_sr1` | `15,081` (`419×`) | `160` | `11` | `96.4%` | `0/33` (`0.0%`, 0/6) | `0/33` (`0.0%`, 0/6) |
| **`shared_t2_e3_sr2`** ($t=2$ + target + bg) | **`17,674` (`491×`)** | `44` | `5` | `7.9%` | **`0/33` (`0.0%`, 0/6)** | **`1/33` (`3.0%`, 1/6)** |
| **`shared_t2_e3_sr2`** | **`17,674` (`491×`)** | `96` | `7` | `94.2%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |
| **`shared_t2_e3_sr2`** | **`17,674` (`491×`)** | `160` | `12` | `96.9%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |

![Additive t-Share Carrier Diffusion Ablation](fig6_shared_carrier_ablation.png)

### Key Findings from Experiment 6
1. **Both Exp 4D and Exp 5B still genuinely break on strictly `deg ≥ 4` births:** Even after stripping all `21` raw-input degree-3 births, overlapping `stride = L/2` cone slicing still recovers `9/33` (`27.3%`, 5/6) on `unit_coupled_c2`, `2/33` at both $L = 44$ and $L = 96$ on `coupled_c2_k2_r6` (`685×`), and `7/33` (`21.2%`, 4/6) at $L = 44$ on `expander_e3_k1_r0`.
2. **Adaptive `pair_cone` shatters both `growing`-only expander mixing AND static 2-share splitting:** Although `expander_e3_k1_r0` and `shared_t2_e3_sr0` both score `0/33` under single-target `cone` at $L \in \{96, 160\}$, merging pairs of target cones breaks `expander_e3_k1_r0` (`6/33 = 18.2%` at $L = 96$, `4/33 = 12.1%` at $L = 160$) and reunites static shares on `shared_t2_e3_sr0` (`4/33 = 12.1%` at both $L = 96$ and $L = 160$).
3. **Active carrier diffusion (`shared_t2_e3_sr2`, `491×`) eliminates every single-target `cone` break (`0/33` across all `L ∈ {44, 96, 160}`) and every `L ∈ {96, 160}` `pair_cone` break — while exposing a residual `1/33` (`3.0%`, 1/6 seeds) `pair_cone` tail at `L = 44`:**
   - Adding post-unit target share refresh (`sr1`, `419×`) cuts `pair_cone` recovery at $L = 96$ to `1/33` (`0/33` at $L = 160$), while leaving `2/33` at $L = 44$ `cone`.
   - Adding the background coprime-stride carrier refresh (`sr2`, `491×`, **28% cheaper** than `coupled_c2_k2_r6` at `685×`) drives single-target `cone` (`stride = L/2`) to **`0/33` (`0.0%`, 0/6 seeds)** across all $L \in \{44, 96, 160\}$ and adaptive `pair_cone` (`stride = L/2`) to **`0/33` (`0.0%`, 0/6 seeds)** across $L \in \{96, 160\}$.
   - **Follow-up stress test (`L = 44` `pair_cone` on `shared_t2_e3_sr2`, `stride = 22`, 6 seeds, `97.9–98.7%` coverage, `21.1 min`):** Because background refreshes stretch fires across more gates, `sr2` leaves `96.2–96.6%` of merged pairs `≤ 24` at $L = 44$ (`over = 3.4–3.8%`). Across `~4,700` overlapping windows (`6` seeds), `5/6` seeds hold at **`0/33`**, while **seed 303** leaks **`1/33` (`3.0%`, 1/6 seeds)** at **`k = 24`** in window `[6534, 6578)`: merging two cones reunited share 0 (`wire 88`, read by bare fire gate `6576`) with share 1 (`wire 89`, accidentally pulled in as an external control by background refresh gate `6544`) alongside `7` `serving` wires. This shows that active 2-share diffusion compresses leakage by an order of magnitude (`27.3% / 21.2% → 0.0% cone, 3.0% pair_cone`), yet a rare $O(1/W)$ pair-merge coincidence survives whenever $L = 44$ cones stay under $k_{\max}$ — confirming that eliminating even rare $t$-tuple reunions requires either $t \ge 3$ shares or non-window-truncatable full-state diffusion.
   - **Scope caveat:** `0/33` (`cone`) and `1/33` (`pair_cone` at $L = 44$, `0/33` at $L \in \{96, 160\}$) characterize resistance against this bounded degree-3 $k_{\max} = 24$ attacker, not a proof of iO security against higher-degree ($d \ge 4$) attacks, larger $k_{\max}$, or global structural analysis.

---

## Experiment 7: Closing the Residual `L = 44` `pair_cone` Tail via Zero-Overhead Active-Share Avoidance & $t = 3$ Ablation

Experiment 6's forensic trace on seed 303 pinpointed the exact mechanism behind the single `1/33` (`3.0%`) `L = 44` `pair_cone` leak on `shared_t2_e3_sr2`: inside `[6534, 6578)`, a bare fire gate read share 0 (`wire 88`) of logical wire 12 while a background refresh gate near the left edge of the window pulled share 1 (`wire 89`) as its external control, reuniting `{88, 89}` alongside wire 12's 3-wire `serving` mask `{160, 166, 173}` inside a merged `k = 24` cone.

To test whether eliminating that accidental external-control collision closes the `L = 44` `pair_cone` tail without adding gates — and to compare against increasing share count to $t = 3$ — we evaluated two constructions (`scripts/run_exp7.py`, strict `deg ≥ 4`, `N = 33`, overlapping `stride = L/2`, 6 seeds):

1. **`shared_t2_e3_sr2_disjoint` (`avoid_active_shares=True`, `491×` — 0% extra gate overhead):** Symmetrically excludes the physical shares of every parallel slot's active `(target, c1, c2)` carriers (plus the immediately preceding logical step's active carriers for step-boundary windows) from the external-control pool of both `_ExpanderMixer.emit` and background paired refreshes. Because all $P = 4$ slots are excluded identically, the schedule reveals nothing about `real_slot` and keeps the exact same `17,674`-gate (`491×`, $W = 192$) footprint as `shared_t2_e3_sr2`.
2. **`shared_t3_e3_sr2` ($t = 3$ additive shares, `782×`, $W = 256$):** Splits each logical wire across 3 additive shares plus its degree-3 `serving` mask (`28,170` gates).

| Construction (`P = 4`, deg-3 mask) | Gates (Overhead) | $L$ | `min_k` (7A) | Cones $> k_{\max}$ (7A / 7B) | **Exp 7A `cone` (`stride=L/2`, `x/33`, seeds)** | **Exp 7B `pair_cone` (`stride=L/2`, `x/33`, seeds)** |
|---|---:|---:|---:|---:|---:|---:|
| `shared_t2_e3_sr2` (Exp 6 baseline) | `17,674` (`491×`) | `44` | `5` | `7.9%` / `3.6%` | `0/33` (`0.0%`, 0/6) | **`1/33` (`3.0%`, 1/6)** |
| **`shared_t2_e3_sr2_disjoint`** (0% overhead) | **`17,674` (`491×`)** | `44` | `5` | `6.9%` / `3.1%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |
| **`shared_t2_e3_sr2_disjoint`** | **`17,674` (`491×`)** | `96` | `7` | `94.3%` / `77.0%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |
| **`shared_t2_e3_sr2_disjoint`** | **`17,674` (`491×`)** | `160` | `12` | `96.9%` / `89.4%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |
| `shared_t3_e3_sr2` ($t = 3$, $W = 256$) | `28,170` (`782×`) | `44` | `5` | `6.7%` / — | **`0/33` (`0.0%`, 0/6)** | — |
| `shared_t3_e3_sr2` | `28,170` (`782×`) | `96` | `7` | `95.0%` / `71.8%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |
| `shared_t3_e3_sr2` | `28,170` (`782×`) | `160` | `10` | `96.3%` / `90.6%` | **`0/33` (`0.0%`, 0/6)** | **`0/33` (`0.0%`, 0/6)** |

### Key Findings from Experiment 7
1. **Zero-overhead active-share avoidance (`shared_t2_e3_sr2_disjoint`, `491×`) drives ALL 6 combinations of `L ∈ {44, 96, 160}` × `{cone, pair_cone}` to `0/33` (`0.0%`, 0/6 seeds):**
   - At `L = 44` `pair_cone` (`stride = 22`, `4,714` overlapping windows across 6 seeds, `98.3%` mean circuit coverage, `1,322.9 s` wall time), `96.9%` of merged cone pairs remained within the `k ≤ 24` budget (`over = 3.1%`, range `2.8–3.4%`) and were solved via GF(2) cubic elimination — confirming the `0/33` result is genuine share separation, not a window-skipping artifact.
   - Because `shared_t2_e3_sr2_disjoint` already closes the `L = 44` `pair_cone` leak at `491×` (0% extra gates over `shared_t2_e3_sr2`), it dominates paying `782×` for $t = 3$ against this attacker; we therefore did not spend an additional ~35 min running `shared_t3_e3_sr2` at `L = 44` `pair_cone`.
2. **Scope caveat:** `0/33` across `L ∈ {44, 96, 160}` under both `cone` and `pair_cone` characterizes resistance against this bounded degree-3, $k_{\max} = 24$ pairwise-cone attacker — not a proof of iO security against higher-degree ($d \ge 4$) attacks, triple-cone merging, larger $k_{\max}$, or global structural analysis.

---

## Scope, Methodology & Threat-Model Caveats

To avoid overstating what these benchmarks prove:
- **Exposure census vs. full blind deobfuscation:** In Attacks 1, 2, and 5, window selection and backward dependency-cone slicing (`_select_candidate_windows`, `extract_target_backward_cones`) are **100% black-box** (using only the published gate list $\mathcal{G}$). The recovery metric then checks whether known deeper internal births of $C$ lie in the degree-$d$ $\mathbb{F}_2$-span of those black-box-selected wires (matching Local Mixing §1.3's exposure census). Positive recovery proves a concrete algebraic distinguisher / information leak within a $k_{\text{cone}}$-wire cubic basis, rather than full end-to-end blind circuit reconstruction. Conversely, `0.0%` recovery means no deeper birth was exposed to *this* degree-3 `L=44, k_max=24` cone attacker — not a proof of iO security against larger windows, degree-4 attacks, or global structural analysis.
- **Zero false positives:** Every discovered $\mathbb{F}_2$ linear combination is overdetermined on training samples ($S \ge M(k_{\max}, d) + 128$) and re-verified on `256` independent validation inputs ($< 2^{-256}$ spurious hit rate), with explicit finite-domain saturation guards ($M(k_{\max}, d) \ll 2^n$).
- **Small-scale empirical regime:** Benchmarks run at $n \in \{14, 16\}$ logical wires, $|C| \in \{36, 44\}$ secret gates, and 3–6 deterministic seeds per configuration. Asymptotic constants may shift at cryptographic widths ($W \sim 10^3\text{–}10^5$), though the structural mechanisms (cone isolation vs. cross-slot helper entanglement vs. small-cone lower tails) are width-independent.
- **Clean-room constructions & conservative lower bound:** Experiments evaluate our open-source Local-Mixing-inspired reversible constructions (`src/crypto_forge/obfuscator.py`), not the CCMR authors' original binary. Experiment 4D used non-overlapping `stride = L` tiling for speed; an overlapping `stride = L/2` scan is strictly stronger, making the `18/54`–`9/54` breaks conservative lower bounds.
