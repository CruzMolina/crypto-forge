# Crypto Forge

An open-source empirical cryptanalysis and width-scaling harness for **non-lattice, reversible-circuit program obfuscation** (Local Mixing / degree-$r$ multi-masking / width-based parallel cover work).

Built to test concrete quantitative questions around Vitalik Buterin's Dec 2026 *width-based / bigkey obfuscation* thesis and Canetti–Chamon–Mucciolo–Ruckenstein's reversible-circuit Local Mixing framework.

## What's Inside

- **Reversible 2-control circuit engine** (`src/crypto_forge/circuit.py`): bit-sliced `uint64` evaluation (64 inputs per word), exact involution inversion, deeper internal-birth extraction (excluding boundary values of degree $\le 2$ in public inputs or outputs), and Barenco Lemma 7.2 dirty-helper multi-control Toffoli ladders.
- **Four obfuscation constructions** (`src/crypto_forge/obfuscator.py`), all satisfying the honest-slice contract $\mathcal{G}(x, 0^{W-n})|_{\text{ans}} = C(x)$:
  1. `local_mix` ($W = n$): identity-pair insertion + commutation shuffling.
  2. `mask_d1` ($r = 1$): linear/XOR band masking.
  3. `mask_d2` / `mask_d3` ($r \in \{2, 3\}$, $K \in \{1, 2\}$): degree-2 quadratic and degree-3 cubic nonlinear band masking with 4-sweep balanced band warmup and dirty-helper masked fires (no operand is ever unmasked in the clear).
  4. `parallel_cover` ($P$ intertwined masked circuits): parallel cover work sharing one wide nonlinear band register.
- **Five automated cryptanalytic attacks** (`src/crypto_forge/attacks/`):
  1. **Direct & Degree-1 GF(2) Affine Cut Census** (`census.py`) with independent validation re-testing (zero false positives).
  2. **Degree-2 / Degree-3 Tensor-Power GF(2) Gaussian Elimination** (`quadratic.py`) measuring both hidden-birth exposure and packed-`uint64` wall-time scaling vs. width $W$.
  3. **Sliding-Window Commutation Cancellation & Peephole Resynthesis** (`resynthesis.py`) measuring compression ratio and post-resynthesis exposure.
  4. **Industrial CDCL SAT Preimage Inversion** (`sat.py`, `CaDiCaL195` via `python-sat`) on the honest slice with unconstrained junk outputs.
  5. **Active-Wire Local-Window & Dependency-Cone Cubic GF(2) Attack** (`local_window.py`) testing whether global width $W$ and parallel cover work $P$ actually stop local-window algebraic extraction.

## Reproduce Everything (~50s on Apple Silicon)

```bash
uv sync --python 3.12
uv run pytest -v
uv run crypto-forge all
```

All raw JSON/CSV measurements, plots, and analysis are saved in [`results/`](results/REPORT.md).

## Key Findings (Summary)

See [`results/REPORT.md`](results/REPORT.md) for full tables and plots:

1. **Sharp algebraic exposure phase transition:** Degree-1 masking defeats direct exposure (`0%`) but is broken by GF(2) affine census (`89.7%`). Degree-2 masking (`K = 1` or `K = 2`) defeats affine census (`0%`) but is broken by degree-2 tensor-power elimination (`65–72%`). Degree-3 cubic masking achieves **`0.0%` direct, `0.0%` affine, `0.0%` degree-2 tensor-power, and `0.0%` post-resynthesis affine exposure** (with balanced band warmup; without warmup, ~1 in 20 sparse cubic masks collapse to identically zero and leak carriers in the clear!).
2. **Width vs. degree trade-off against tensor-power Gaussian elimination:** At degree 1, reaching $2^{80}$ bit-ops requires $W \approx 1.5 \times 10^8$ wires (width alone fails). At degree 2, $2^{80}$ bit-ops needs $W = 17{,}529$ wires ($4.49 \times 10^6$ for $2^{128}$). At **degree 3**, $2^{80}$ bit-ops is reached at just **$W = 974$ wires** and **$2^{128}$ bit-ops at $W = 39{,}239$ wires** — a **114× width reduction** over degree 2.
3. **CDCL SAT preimage wall & parallel-cover cone-of-influence:** Naive $W = n$ local mixing is inverted by `CaDiCaL195` with **0 conflicts** (`0.3 ms`) via backward unit propagation. Honest-slice junk outputs + nonlinear masking trigger exponential conflict growth (`9,906` median conflicts at $n = 14$ for `mask_d3_k1`). Uncoupled parallel decoy slots can be pruned via static cone-of-influence unless coupled into the shared band/closing layers.
4. **The Width Paradox, Coupling Frontier & Mask-Rotation Trap (Experiment 4):** Scaling global width $4\times$ ($W = 64 \to 256$) inflates global cubic monomials $64\times$ (`43.7k` $\to$ `2.80M`), yet a black-box backward dependency-cone cubic attack gets **$1.8\times$ faster** (`8.77 s` $\to$ `4.87 s`) and still recovers **`42.1–51.2%`** of hidden births at $W = 256$ ($k_{\text{cone}} \approx 16.7$, $3{,}573\times$ monomial reduction). Uncoupled unit interleaving across $P = 4$ parallel circuits fools naive sliding windows (`0%`) while shrinking $k_{\text{cone}}$ (`18.5` $\to$ `11.7`). Shared-helper cross-slot coupling (`unit_coupled_c2`) pushes $k_{\text{cone}}$ up (`11.7` $\to$ `19.8`) and cuts recovery `10×` (`35.4%` $\to$ `3.0%`). Surprisingly, periodic per-wire dynamic mask rotation (`r = 6`, add-new-then-remove-old) **backfires 9×** (`3.0%` $\to$ `27.9%`) because isolated rotation gadgets act as compact ~9-wire local unmasking oracles.
