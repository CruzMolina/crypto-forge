# Crypto Forge

An open-source empirical cryptanalysis and width-scaling harness for **non-lattice, reversible-circuit program obfuscation** (Local Mixing / degree-$r$ multi-masking / width-based parallel cover work).

Built to test concrete quantitative questions around Vitalik Buterin's Dec 2026 *width-based / bigkey obfuscation* thesis and Canetti–Chamon–Mucciolo–Ruckenstein's reversible-circuit Local Mixing framework.

## What's Inside

- **Reversible 2-control circuit engine** (`src/crypto_forge/circuit.py`): bit-sliced `uint64` evaluation (64 inputs per word), exact involution inversion, deeper internal-birth extraction (excluding boundary values of degree $\le 2$ in public inputs or outputs), and Barenco Lemma 7.2 dirty-helper multi-control Toffoli ladders.
- **Five obfuscation constructions** (`src/crypto_forge/obfuscator.py`), all satisfying the honest-slice contract $\mathcal{G}(x, 0^{W-n})|_{\text{ans}} = C(x)$:
  1. `local_mix` ($W = n$): identity-pair insertion + commutation shuffling.
  2. `mask_d1` ($r = 1$): linear/XOR band masking.
  3. `mask_d2` / `mask_d3` ($r \in \{2, 3\}$, $K \in \{1, 2\}$): degree-2 quadratic and degree-3 cubic nonlinear band masking with 4-sweep balanced band warmup and dirty-helper masked fires (no operand is ever unmasked in the clear).
  4. `parallel_cover` / `interleaved_cover` ($P$ intertwined masked circuits): parallel cover work sharing one wide nonlinear band register, with configurable whole-fire, uncoupled-unit, random-coupled, and deterministic Cayley-expander (`unit_expander`) mixing + optional two-phase dynamic mask rotation.
  5. `shared_expander` ($t$-share additive carrier diffusion + Cayley-expander mixing + symmetric paired share-refreshes): splits each logical wire across $t \ge 2$ additive shares plus a degree-$r$ mask and continuously refreshes carriers using freshly Cayley-mixed `growing` wires.
- **Five automated cryptanalytic attacks** (`src/crypto_forge/attacks/`):
  1. **Direct & Degree-1 GF(2) Affine Cut Census** (`census.py`) with independent validation re-testing (zero false positives).
  2. **Degree-2 / Degree-3 Tensor-Power GF(2) Gaussian Elimination** (`quadratic.py`) measuring both hidden-birth exposure and packed-`uint64` wall-time scaling vs. width $W$.
  3. **Sliding-Window Commutation Cancellation & Peephole Resynthesis** (`resynthesis.py`) measuring compression ratio and post-resynthesis exposure.
  4. **Industrial CDCL SAT Preimage Inversion** (`sat.py`, `CaDiCaL195` via `python-sat`) on the honest slice with unconstrained junk outputs.
  5. **Active-Wire Local-Window & Dependency-Cone Cubic GF(2) Attack** (`local_window.py`) testing whether global width $W$ and parallel cover work $P$ actually stop local-window algebraic extraction.

## Reproduce Everything

```bash
uv sync --python 3.12
uv run pytest -v
uv run crypto-forge all --fast   # Experiments 1–3 (~50s on Apple Silicon)
uv run crypto-forge all          # Full Experiments 1–4D (~16 min on Apple Silicon)
uv run python scripts/run_exp5.py  # Experiment 5: deterministic Cayley-expander mixing
uv run python scripts/run_exp6.py  # Experiment 6: additive t-share carrier diffusion & pair_cone
uv run python scripts/run_exp7.py  # Experiment 7: zero-overhead active-share avoidance & t=3 ablation
```

All raw JSON/CSV measurements, plots, and analysis (including threat-model caveats) are saved in [`results/REPORT.md`](results/REPORT.md).

## Key Findings (Summary)

See [`results/REPORT.md`](results/REPORT.md) for full tables and plots:

1. **Sharp algebraic exposure phase transition:** Degree-1 masking defeats direct exposure (`0%`) but is broken by GF(2) affine census (`89.7%`). Degree-2 masking (`K = 1` or `K = 2`) defeats affine census (`0%`) but is broken by degree-2 tensor-power elimination (`65–72%`). Degree-3 cubic masking achieves **`0.0%` direct, `0.0%` affine, `0.0%` degree-2 tensor-power, and `0.0%` post-resynthesis affine exposure** (with balanced band warmup; without warmup, sparse initial cubic masks collapse to identically zero and leak carriers in the clear).
2. **Width vs. degree trade-off against global tensor-power elimination:** At degree 1, reaching $2^{80}$ bit-ops requires $W \approx 1.5 \times 10^8$ wires (width alone fails). At degree 2, $2^{80}$ bit-ops needs $W = 17{,}529$ wires ($4.49 \times 10^6$ for $2^{128}$). At **degree 3**, $2^{80}$ bit-ops is reached at **$W = 974$ wires** and **$2^{128}$ bit-ops at $W = 39{,}239$ wires** — a **114× width reduction** over degree 2.
3. **CDCL SAT preimage wall & parallel-cover cone-of-influence:** Naive $W = n$ local mixing is inverted by `CaDiCaL195` with **0 conflicts** (`0.3 ms`) via backward unit propagation. Honest-slice junk outputs + nonlinear masking trigger exponential conflict growth (`9,906` median conflicts at $n = 14$ for `mask_d3_k1`). Uncoupled parallel decoy slots can be pruned via static cone-of-influence unless coupled into the shared band/closing layers.
4. **The Width Paradox, Small-Cone Tail Break & Why Median Expansion Fails (Experiment 4):**
   - **Width Paradox (4A):** Scaling global width $4\times$ ($W = 64 \to 256$) inflates global cubic monomials $64\times$ (`43.7k` $\to$ `2.80M`), yet a black-box backward dependency-cone cubic attack gets **$1.8\times$ faster** (`8.77 s` $\to$ `4.87 s`) and still recovers **`13–16/31` (`41.9–51.6%`)** of hidden births at $W = 256$ ($k_{\text{cone}} \approx 16.7$, $3{,}573\times$ monomial reduction).
   - **Uncoupled interleaving backfires on $k_{\text{cone}}$ (4B):** Interleaving $P = 4$ disjoint-helper slots fools naive windows (`0/31`) while *shrinking* $k_{\text{cone}}$ (`18.5` $\to$ `11.7`, `4.2×` faster attack).
   - **Uncapped adaptive-window full scanning breaks EVERY random-coupled defense (4D, 6 seeds, `95–99.8%` coverage, $N = 54$ births):** Under a capped short scan (`max_windows = 60, L = 44`), cross-slot coupling + $K = 2$ masking + rotation *appeared* to drop recovery to `0/31–1/31`. Removing the cap (`max_windows = None`) and sweeping $L \in \{44, 96, 160\}$ exposes a **Goldilocks window at $L = 96$**: although `65–82%` of cones exceed $k_{\max} = 24$ (median $k_{\text{cone}} \approx 36\text{–}38$), the **`18–35%` small-cone tail** breaks every construction — `unit_coupled_c2` (**`18/54` = `33.3%`, 6/6 seeds, `8.9 s`**), `coupled_c2_k1_r6` (**`15/54` = `27.8%`** at $L=44$, **`14/54` = `25.9%`** at $L=96$), `coupled_c2_k2_r0` (**`13/54` = `24.1%`, 5/6 seeds**), and even `coupled_c2_k2_r6` at **`684×` gate overhead** (**`9/54` = `16.7%`, 6/6 seeds**).
   - **Design rule:** Median cone expansion is a mirage; stopping adaptive-$L$ dependency-cone attacks requires **deterministic worst-case minimum cone expansion** over the active carriers themselves, not just ancilla mixing.
5. **Deterministic Cayley-Expander Mixing & the Ancilla-Only Obstruction (Experiment 5, 6 seeds, `stride = L` & `stride = L/2`):**
   - **Expander > Random at identical gate count (`184×`, `stride = L`):** Replacing random coupling (`unit_coupled_c2`, `6,637` gates) with deterministic Cayley-expander mixing on a compact $m = 8$ shared helper bank (`expander_e2_k1_r0`, `6,620` gates) raises $L = 96$ cone overflow from `77.5% → 87.6%` (`90.4%` at `e = 4`, `216×`) and cuts $L = 96$ recovery more than in half (**`18/54 = 33.3%` → `8/54 = 14.8%`**, down to **`7/54 = 13.0%`** at `e = 3`).
   - **Yet `min_k` stays pinned at `5` — ancilla-only mixing still fails:** Under a $2\times$ denser overlapping scan (`stride = L/2`), every expander configuration still leaks **`12/54` (`22.2%`) to `23/54` (`42.6%`)** at $L = 44$ (and adding `r = 6` rotation doubles $L = 96$ recovery from `7/54 → 14/54` at `324×`). The root cause is **left-boundary window truncation + read-only `serving` masks**: the first 1–2 MCT units right after any window's left edge `start` see zero preceding expander gates inside `[start, end)`, pinning `min_k = 5–11` while static `serving` masks still unmask the target at `end` (which also explains why halving `stride` creates $2\times$ as many left-edge cuts and doubles recovery). Closing the tail requires **full-carrier reversible expander diffusion** over `data ∪ serving`, not dirty-helper mixing alone.
6. **Additive $t$-Share Carrier Diffusion Closes the Tail Against Overlapping `cone` & Adaptive `pair_cone` Attacks (Experiment 6, strict `deg ≥ 4` births, $N = 33$, 6 seeds):**
   - **Forensic audit catch (`exclude_input_degree = 3`):** Filtering only `deg ≤ 2` births in $x$ left `21/54` births already degree-3 in raw $x$ (giving spurious `[0, 96)` pre-fire hits before any gate of $C$ runs). Restricting to the `33` strictly `deg ≥ 4` births isolates genuine obfuscation breaks — on which Exp 4D (`unit_coupled_c2`: `9/33 = 27.3%`; `coupled_c2_k2_r6` at `685×`: `2/33 = 6.1%` at $L=44, 96$) and Exp 5B (`expander_e3_k1_r0`: `7/33 = 21.2%` at $L=44$) still break.
   - **Adaptive `pair_cone` breaks static sharing and `growing`-only expanders:** Merging pairs of target cones ($\le k_{\max}$) at $L \in \{96, 160\}$ (`stride = L/2`) breaks both `expander_e3_k1_r0` (`6/33 = 18.2%`, `4/33 = 12.1%`) and unrefreshed 2-share `shared_t2_e3_sr0` (`4/33 = 12.1%` at both $L=96, 160$).
   - **Active carrier diffusion (`shared_t2_e3_sr2`, `491×` — 28% cheaper than `685×` random defense):** Combining $t = 2$ additive carrier sharing + `e = 3` Cayley expander + symmetric target & background paired share-refreshes achieves **`0/33` (`0.0%`, 0/6 seeds)** across all $L \in \{44, 96, 160\}$ (`cone`, `stride = L/2`) AND **`0/33` (`0.0%`, 0/6 seeds)** across $L \in \{96, 160\}$ (`pair_cone`, `stride = L/2`). Pushing `pair_cone` down to $L = 44$ (`stride = 22`, `21 min`, `98.3%` coverage) still holds `5/6` seeds at `0/33` while exposing a single **`1/33` (`3.0%`, 1/6 seeds, `k = 24`)** fire-region coincidence on seed 303 where a background refresh's external control reunited both shares of logical wire 12 inside one 44-gate window.
7. **Zero-Overhead Active-Share Avoidance Closes the Residual `L = 44` `pair_cone` Leak (Experiment 7, strict `deg ≥ 4`, $N = 33$, 6 seeds):**
   - Symmetrically excluding all $P$ slots' current- and previous-step active `(target, c1, c2)` share wires from external controls of both `_ExpanderMixer` and background refreshes (`shared_t2_e3_sr2_disjoint`, `avoid_active_shares=True`) adds **0% extra gate overhead** (`17,674` gates, `491×`) and achieves **`0/33` (`0.0%`, 0/6 seeds)** across every tested combination of $L \in \{44, 96, 160\}$ under BOTH `cone` and adaptive `pair_cone` (`4,714` overlapping `L = 44` windows, `98.3%` coverage, `96.9%` of merged pairs solved within $k_{\max} = 24$). The $t = 3$ ablation (`shared_t3_e3_sr2`, `782×`) likewise holds `0/33` on `L ∈ {44, 96, 160}` `cone` and `L ∈ {96, 160}` `pair_cone`.

## Scope & Caveats

Window selection and backward dependency-cone extraction are 100% black-box (using only the published gate list), while the recovery metric tests whether known deeper births of $C$ lie in the degree-$d$ $\mathbb{F}_2$-span of those wires (following Local Mixing §1.3's exposure census). Positive recovery is a concrete algebraic distinguisher / leak; `0.0%` recovery indicates resistance to this specific bounded attacker (`L ∈ {44, 96, 160}, k_max = 24, d = 3`), not a proof of iO security.
