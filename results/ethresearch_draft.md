To test the "width + parallel cover work vs. tensor-power Gaussian elimination" intuition empirically on reversible-circuit obfuscation (in the Local Mixing / CCMR gate model), I built a small open-source harness (`crypto-forge`) that evaluates four constructions — naive $W = n$ local mixing, degree-1/2/3 nonlinear band masking (using Barenco Lemma 7.2 dirty-helper Toffoli ladders so operands are never unmasked in the clear), and intertwined parallel cover work — against four automated attacks: direct/affine GF(2) cut census, degree-2/3 tensor-power GF(2) Gaussian elimination, sliding-window commutation resynthesis, and CDCL SAT (`CaDiCaL195`) preimage inversion on the honest slice.

Three concrete numbers stood out from the first sweep (all reproducible in ~50s on an M2 Pro):

1. **Width alone fails against algebraic cut attacks unless paired with nonlinear mask degree.**
   At $n = 14$ ($2^{14} = 16{,}384 \gg M(W, 2)$ so the function space isn't saturated), degree-1 XOR masking drops direct exposure to `0%` but leaves `89.7%` of deeper internal births affinely exposed. Degree-2 masking (even with $K = 2$ masks per wire) drops affine exposure to `0%`, yet degree-2 tensor-power elimination still recovers `65–72%`. Raising to **degree-3 cubic masking** (with balanced nonlinear band warmup) drops direct, affine, degree-2 tensor-power, and post-resynthesis affine exposure all to **`0.0%`**.

2. **Exact width crossover for tensor-power Gaussian elimination ($M(W, d)^3 / 3$ bit-ops):**
   - Degree 1 (affine): needs $W \approx 1.5 \times 10^8$ wires to reach $2^{80}$ bit-ops.
   - Degree 2 (quadratic): reaches $2^{64}$ at $W = 2{,}761$, $2^{80}$ at $W = 17{,}529$, and $2^{128}$ at $W = 4.49 \times 10^6$ wires (measured `0.59s` at $W = 96$ on M2 Pro, empirical slope $W^{4.63}$ approaching $W^6$).
   - **Degree 3 (cubic):** reaches $2^{64}$ at just **$W = 284$**, $2^{80}$ at **$W = 974$**, and $2^{128}$ at **$W = 39{,}239$ wires** (measured `0.93s` at $W = 32$, empirical slope $W^{7.04}$ approaching $W^9$) — a **114x width reduction** relative to degree 2, easily inside a ~1 GB bigkey budget.

3. **Two practical traps the harness caught automatically:**
   - **Degenerate zero-masking without warmup:** Without balanced full-band warmup sweeps before applying cubic masks, sparse initial band wires occasionally satisfied $b_a \wedge b_b = 0$ identically, silently exposing a carrier wire in the clear across multiple cuts (explaining empirically why Local Mixing Stage 2 requires `pregrow` warmup sweeps).
   - **Cone-of-influence pruning on parallel cover work against CDCL SAT:** On `CaDiCaL195`, naive $W = n$ local mixing inverts with **0 conflicts** (`0.3 ms`) via backward unit propagation, while honest-slice junk outputs + degree-3 masking jump to `9,906` median conflicts at $n = 14$ (`0.58 s`). However, adding a second parallel decoy circuit (`W = 90`, `7,290` conflicts) only helps SAT hardness if the decoy slots are cross-coupled into the shared band/closing layers; otherwise the solver prunes separable decoy lanes from the answer register's cone of influence.

Happy to share the repo/repro scripts or extend the attack suite (e.g., narrow-window ANF resynthesis or Zhandry's split-circuit distinguisher) if anyone is interested in benchmarking specific candidate constructions.
