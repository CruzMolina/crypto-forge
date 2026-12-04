# Empirical Tests of Width-Based Reversible-Circuit Obfuscation: The Width Paradox, Adaptive Dependency-Cone Slicing, and Why Median Expansion Is a Mirage

## Motivation

Recent discussion around non-lattice reversible-circuit obfuscation (Canetti–Chamon–Mucciolo–Ruckenstein Local Mixing, and [Vitalik's "bigkey" / width-based obfuscation & parallel-cover-work post](https://ethresear.ch/t/some-non-consensus-optimistic-predictions-on-the-future-of-fhe-and-obfuscation-given-recent-lattice-news/26316)) asks whether scaling global circuit width $W$ and nonlinear mask degree $r$ pushes algebraic tensor-power attacks past practical compute budgets ($O(\binom{W}{d}^3) = O(W^{3d})$).

To test these intuitions quantitatively, we built an open-source, deterministic Python/NumPy/PySAT harness (`crypto-forge`) implementing 4 reversible obfuscators (all verified on the honest slice $\mathcal{G}(x, 0^{W-n})|_{\text{ans}} = C(x)$) and 5 automated attacks:
1. Direct + degree-1 $\mathbb{F}_2$ affine cut census,
2. Global degree-2 / degree-3 tensor-power $\mathbb{F}_2$ Gaussian elimination,
3. Sliding-window commutation cancellation & peephole resynthesis,
4. CDCL SAT (`CaDiCaL195`) honest-slice preimage inversion, and
5. **Black-box active-wire local-window & backward dependency-cone cubic $\mathbb{F}_2$ elimination.**

---

## Four Empirical Findings

### 1. Global tensor-power scaling favors degree 3 × width — *if* the attacker must solve globally
- On $n = 14$ logical wires ($|C| = 44$, 3 seeds, finite-domain saturation prevented via $M(W, 2) \ll 2^{14}$), exposure exhibits a sharp phase transition: degree-1 masking is broken by affine census (`89.7%`); degree-2 masking ($K = 1$ or $K = 2$) is broken by degree-2 tensor elimination (`65.2–72.4%`); degree-3 cubic masking with 4-sweep balanced band warmup hits **`0.0%` direct / `0.0%` affine / `0.0%` degree-2 / `0.0%` post-resynthesis**.
- Globally, cubic Gaussian elimination scales as $M(W, 3)^3 / 3$ (measured $W^{7.04}$ on M2 Pro up to $W = 32$, asymptotic $W^9$), crossing $2^{80}$ bit-ops at **$W = 974$** wires and $2^{128}$ bit-ops at **$W = 39{,}239$** wires (vs. $4.49 \times 10^6$ wires for degree 2).

### 2. The Width Paradox: global width $W$ alone does NOT stop local dependency-cone cubic attacks
A realistic adversary does not run cubic elimination over all $W$ wires. Using only the published gate list $\mathcal{G}$ (100% black-box), Attack 5 scans sliding windows $G[\text{start}:\text{end}]$ with repeated target writes, extracts backward dataflow dependency cones `cone(t)` of size $k_{\text{cone}} \le k_{\text{win}}$, and runs degree-3 $\mathbb{F}_2$ elimination inside budget $k_{\max} = 24$ (on $n = 16$, $2^{16} = 65{,}536 \gg M(24, 3) = 2{,}325$, re-verified on 256 independent validation inputs):

| Global Width $W$ (`mask_d3_k1`) | Global $M(W, 3)$ | Naive $k_{\text{win}}$ (Rec) | Cone $k_{\text{cone}}$ | Monomial Reduction | **Cone Recovery (`x/31`)** | **Wall Time** |
|---:|---:|---:|---:|---:|---:|---:|
| `64` | `43,745` | `26.7` (`35.4%`) | `18.3` | `43×` | **`16/31` (`51.6%`)** | `8.77 s` |
| `128` | `349,633` | `33.3` (`0.0%`) | `16.5` | `474×` | **`13/31` (`41.9%`)** | `5.45 s` |
| **`256`** | **`2,796,417`** | `34.3` (`0.0%`) | **`16.7`** | **`3,573×`** | **`13/31` (`41.9%`)** | **`4.87 s`** |

Widening the circuit $4\times$ inflates global cubic work by $>2.6 \times 10^5\times$, **yet makes the local dependency-cone attack $1.8\times$ *faster*** because wider random helper pools reduce accidental inter-fire collisions, isolating each fire's dependency cone at $k_{\text{cone}} \approx 16.5$ independent of $W$.

### 3. Uncoupled parallel interleaving fools naive windows while *shrinking* dependency cones
Interleaving $P = 4$ parallel degree-3 masked circuits at the atomic-unit level on **disjoint** helper pools (`unit_uncoupled`, `5,609` gates) blows up naive window width (`k_win = 24.0 → 34.7`, driving naive window recovery to `0/31`) while **shrinking** `k_cone` from `18.5` down to **`11.7`**, speeding up cone elimination **`4.2×`** (`8.48 s → 2.00 s`, `4/31` recovery).

### 4. Uncapped adaptive-window full scanning breaks EVERY random-coupled defense via the small-cone tail
Sharing one dirty-helper pool across $P = 4$ slots with `c = 2` cross-slot nonlinear Toffolis per unit (`unit_coupled_c2`), doubling to $K = 2$ cubic masks, and adding two-phase cross-slot shuffled mask rotation (`r = 6`) **appeared** to suppress cone recovery to `0/31–1/31` under a fixed capped scan (`max_windows = 60, L = 44`).

That turned out to be a **benchmarking mirage** caused by window-cap dilution (`max_windows = 60` scanned only `10.7%` of a 24.6k-gate circuit) and a window too short to span an interleaved fire. Removing the cap (**`max_windows = None`, `95.4–99.8%` full-circuit coverage across 6 seeds, $N = 54$ deeper births**) and sweeping $L \in \{44, 96, 160\}$ breaks **every single construction tested** at the Goldilocks window $L = 96$:

| Construction (`P=4`, `c=2`) | Gates (Overhead) | $L = 44$ (`x/54`) | **$L = 96$ (`x/54`, seeds broken)** | Cones $> k_{\max}$ at $L = 96$ | $L = 96$ Time | $L = 160$ (`x/54`) |
|---|---:|---:|---:|---:|---:|---:|
| `unit_coupled_c2` ($K=1$, static) | `6,637` (`184×`) | `14/54` (`25.9%`) | **`18/54` (`33.3%`, 6/6)** | `77.5%` (med `k=38.2`) | **`8.9 s`** | `0/54` (`0.0%`) |
| `coupled_c2_k1_r6` ($K=1$, `r=6` rot) | `10,458` (`291×`) | **`15/54` (`27.8%`)** | **`14/54` (`25.9%`, 6/6)** | **`65.3%`** (med `k=35.8`) | `27.8 s` | `0/54` (`0.0%`) |
| `coupled_c2_k2_r0` ($K=2$, static) | `16,948` (`471×`) | `3/54` (`5.6%`) | **`13/54` (`24.1%`, 5/6)** | `82.4%` (med `k=37.8`) | **`22.1 s`** | `0/54` (`0.0%`) |
| `coupled_c2_k2_r6` ($K=2$, `r=6` rot) | `24,638` (`684×`) | `2/54` (`3.7%`) | **`9/54` (`16.7%`, 6/6)** | **`70.2%`** (med `k=36.0`) | `56.6 s` | `1/54` (`1.9%`) |

![Active-Wire Local-Window & Dependency-Cone Scaling](https://raw.githubusercontent.com/CruzMolina/crypto-forge/main/results/fig4_local_window_vs_width.png)

**Two core mechanisms:**
1. **Median cone expansion is not security — worst-case *minimum* cone expansion is security.** At $L = 96$, `65–82%` of cones exceed $k_{\max} = 24$ (which actually makes the attack **3.5–4× faster** than $L = 44$ because oversized cones are skipped in microseconds!), yet the remaining `18–35%` tail of smaller cones breaks `17–33%` of hidden births across `5/6–6/6` seeds — even at `684×` gate overhead.
2. **Per-wire mask rotation degrades cone expansion:** Even when shuffled across slots in two phases, isolated `w ^= prod(m)` refresh gadgets touch only 5 wires, shrinking median `k_cone` (`19.2 → 17.2` at $L=44$) and reducing the fraction of oversized cones at $L = 96$ (`77.5% → 65.3%` for $K=1$; `82.4% → 70.2%` for $K=2$).

---

## Construction Takeaway & Honest Scope

- **What this implies for bigkey / width-based obfuscators:** Probabilistic/random helper coupling leaves a fatal lower tail of small dependency cones that an adaptive-$L$ attacker exploits cheaply. Stopping local dependency-cone slicing requires **deterministic worst-case cone expansion** (e.g., an expander-graph mixing schedule guaranteeing that *every* window's minimum backward cone exceeds the algebraic budget) with any mask refreshes fused inside wide mixing layers rather than emitted as per-wire gadgets.
- **Threat-model caveat:** Window selection and backward cone slicing are 100% black-box (using only the published gate list $\mathcal{G}$), while the recovery metric tests whether known deeper births of $C$ lie in the cubic $\mathbb{F}_2$-span of those cones (following Local Mixing §1.3's exposure census). Positive recovery is a concrete local algebraic distinguisher / leak (`< 2^-256` false-positive rate via 256 independent validation inputs), rather than full blind circuit reconstruction. Tested at $n \in \{14, 16\}$, $|C| \in \{36, 44\}$.
- **Clean-room constructions:** Benchmarks test our open-source Local-Mixing-inspired reversible constructions (`src/crypto_forge/obfuscator.py`), not the CCMR authors' original binary.
- **Conservative attacker lower bound:** Experiment 4D used non-overlapping `stride = L` tiling for speed; an overlapping `stride = L/2` scan is strictly stronger, so the `18/54`–`9/54` breaks are conservative lower bounds.

*(Full reproducible code, deterministic seeds, CSVs, and 4 figures: https://github.com/CruzMolina/crypto-forge)*
