# Empirical Tests of Width-Based Reversible-Circuit Obfuscation: The Width Paradox, Dependency-Cone Slicing, and a Mask-Rotation Side-Channel

> **Draft only — local working copy (not posted).**

## Motivation

Recent discussion around non-lattice reversible-circuit obfuscation (Canetti–Chamon–Mucciolo–Ruckenstein Local Mixing, and Vitalik's width-based / "bigkey" + parallel-cover-work intuition) asks whether scaling global circuit width $W$ and nonlinear mask degree $r$ pushes algebraic tensor-power attacks past practical compute budgets ($O(\binom{W}{d}^3) = O(W^{3d})$).

To test these claims quantitatively instead of hand-waving, we built an open-source, deterministic Python/NumPy/PySAT harness (`crypto-forge`) implementing 4 reversible obfuscators (all verified on the honest slice $\mathcal{G}(x, 0^{W-n})|_{\text{ans}} = C(x)$) and 5 automated attacks:
1. Direct + degree-1 $\mathbb{F}_2$ affine cut census,
2. Global degree-2 / degree-3 tensor-power $\mathbb{F}_2$ Gaussian elimination,
3. Sliding-window commutation cancellation & peephole resynthesis,
4. CDCL SAT (`CaDiCaL195`) honest-slice preimage inversion, and
5. **Active-wire local-window & backward dependency-cone cubic $\mathbb{F}_2$ elimination.**

---

## Four Empirical Findings

### 1. Global tensor-power scaling favors degree 3 × width — *if* the attacker must solve globally
- On $n = 14$ logical wires ($|C| = 44$, 3 seeds, finite-domain saturation prevented via $M(W, 2) \ll 2^{14}$), exposure exhibits a clean phase transition: degree-1 masking is broken by affine census (`89.7%`); degree-2 masking ($K = 1$ or $K = 2$) is broken by degree-2 tensor elimination (`65.2–72.4%`); degree-3 cubic masking with 4-sweep balanced band warmup hits **`0.0%` direct / `0.0%` affine / `0.0%` degree-2 / `0.0%` post-resynthesis**.
- Globally, cubic Gaussian elimination scales as $M(W, 3)^3 / 3$ (measured $W^{7.04}$ on M2 Pro up to $W = 32$, asymptotic $W^9$), crossing $2^{80}$ bit-ops at **$W = 974$** wires and $2^{128}$ bit-ops at **$W = 39{,}239$** wires (vs. $4.49 \times 10^6$ wires for degree 2).

### 2. The Width Paradox: global width $W$ alone does NOT stop local dependency-cone cubic attacks
A realistic adversary does not run cubic elimination over all $W$ wires. Using only the published gate list $\mathcal{G}$ (100% black-box), our Attack 5 scans sliding windows $G[\text{start}:\text{end}]$ ($L = 44$ gates) with repeated target writes, extracts backward dataflow dependency cones `cone(t)` of size $k_{\text{cone}} \le k_{\text{win}}$, and runs degree-3 $\mathbb{F}_2$ elimination inside budget $k_{\max} = 24$ (on $n = 16$, $2^{16} = 65{,}536 \gg M(24, 3) = 2{,}325$, re-verified on 256 independent validation inputs):

| Global Width $W$ (`mask_d3_k1`) | Global $M(W, 3)$ | Naive $k_{\text{win}}$ (Rec) | Cone $k_{\text{cone}}$ | Monomial Reduction | **Cone Recovery** | **Wall Time** |
|---:|---:|---:|---:|---:|---:|---:|
| `64` | `43,745` | `26.7` (`35.4%`) | `18.3` | `43×` | **`51.2%`** | `8.77 s` |
| `128` | `349,633` | `33.3` (`0.0%`) | `16.5` | `474×` | **`42.1%`** | `5.45 s` |
| **`256`** | **`2,796,417`** | `34.3` (`0.0%`) | **`16.7`** | **`3,573×`** | **`42.1%`** | **`4.87 s`** |

Widening the circuit $4\times$ inflates global cubic work by $>2.6 \times 10^5\times$, **yet makes the local dependency-cone attack $1.8\times$ *faster*** because wider random helper pools reduce accidental inter-fire collisions, isolating each fire's dependency cone at $k_{\text{cone}} \approx 16.5$ independent of $W$.

### 3. Parallel cover work only stops cone slicing when slots are algebraically cross-coupled on shared helpers
Interleaving $P = 4$ parallel degree-3 masked circuits at the atomic-unit level with **disjoint** helper pools (`unit_uncoupled`) fools naive windows (`0.0%`) while **shrinking** $k_{\text{cone}}$ from `18.5` down to **`11.7`** (`2.00 s`, `12.8%` recovery — $4.2\times$ faster to attack than un-interleaved `whole_fire`).

By contrast, sharing ONE compact dirty-helper pool across all $P = 4$ slots and injecting `c = 2` cross-slot nonlinear Toffoli gates into the shared helper pool between atomic units (`unit_coupled_c2`, 100% functionality-preserving since Barenco Lemma 7.2 restores dirty helpers) entangles backward cones across slots: $k_{\text{cone}}$ rises from `11.7` to `19.8` (`21.0` at `c = 6`) and recovery drops `10×` from `35.4%` to **`3.0%`** at `184×` gate overhead.

### 4. Dynamic mask rotation is a side-channel trap at $K = 1$, and only reaches `0.0%` at $K = 2$ with shuffled separation (`684×` overhead)

| Construction ($P$, $K$, Rotation `r`) | Gates (Overhead) | Cone $k_{\text{cone}}$ | **Cone Recovery** |
|---|---:|---:|---:|
| `unit_coupled_c2` ($P=4, K=1$, static) | `6,637` (`184×`) | `19.8` | **`3.0%`** |
| `coupled_c2_k1_r6` ($P=4, K=1$, `r=6` two-phase shuffled) | `10,458` (`291×`) | **`17.5`** | **`16.5%`** *(5.5× worse!)* |
| `d3_k2_p1` ($P=1, K=2$, static, no cover) | `3,984` (`111×`) | `20.0` | **`38.4%`** |
| `coupled_c2_k2_r0` ($P=4, K=2$, static) | `16,948` (`471×`) | `20.3` | **`3.7%`** |
| **`coupled_c2_k2_r6`** ($P=4, K=2$, `r=6` two-phase shuffled) | `24,638` (`684×`) | `18.2` | **`0.0%`** |

- **Why $K = 1$ rotation backfires:** Even when all new-mask units and old-mask units are shuffled across all $P \cdot n = 64$ wires in two separate phases with `c = 2` coupling, any single `w ^= prod(m_old)` refresh unit touches only `{w, m_old, 1 helper}` (5 wires), handing the cone slicer `w`'s complete cubic mask in one compact gadget (`16.5%` recovery; unshuffled per-wire rotation is even worse at `27.9%`).
- **Why $K = 2$ shuffled two-phase rotation hits `0.0%`:** With two independent cubic masks per wire, shuffling all `128` refresh units per phase separates `m_1` and `m_2` of the same wire across $\sim 1{,}000$ gates, so a 44-gate local cone rarely sees both masks at once — closing recovery to `0.0%` across all 3 seeds, at `684×` gate overhead.

---

## Honest Scope & Limitations
1. **Exposure census vs. full blind deobfuscation:** Window and cone extraction are 100% black-box, while the recovery rate tests whether known deeper births of $C$ lie in the cubic span of those black-box cones (matching Local Mixing §1.3). Positive recovery proves a concrete local algebraic leak; `0.0%` recovery at `coupled_c2_k2_r6` does **not** prove iO security against larger windows, degree-4 elimination, or global structural/SAT attacks.
2. **Small-$n$ regime:** Tested at $n \in \{14, 16\}$, $|C| \in \{36, 44\}$, 3 deterministic seeds.
3. **Open question for width-based constructions:** Can mask refreshes be algebraically fused across many wires inside a wide reversible mixing layer so `0.0%` local-cone exposure is achieved without paying `~684×` gate blowup?

*(Full reproducible code, CSVs, and 4 figures in `crypto-forge` — link to be inserted upon publication.)*
