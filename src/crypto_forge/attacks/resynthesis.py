"""Attack 3: Sliding-Window Commutation Cancellation & Peephole Resynthesis.

Models an adversary who scans a published reversible circuit with a sliding window of width L,
moves commuting gates past each other to cancel identical involutions (`g * g = id`), and
re-evaluates direct + affine exposure on the simplified circuit.

This tests two phenomena highlighted by Local Mixing:
  1. Compression ratio: naive local mixing collapses under peephole cancellation, whereas
     degree-r masked fires resist local cancellation.
  2. Re-exposure delta: does local simplification re-expose previously hidden internal births?
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from crypto_forge.attacks.census import CensusResult, run_affine_census
from crypto_forge.circuit import Circuit, Gate
from crypto_forge.obfuscator import ObfuscatedCircuit


def simplify_commuting_cancellations(circuit: Circuit, window: int = 32, max_passes: int = 6) -> Circuit:
    """Iteratively cancel identical gates that commute across every intervening gate in `window`."""
    gates = list(circuit.gates)
    for _ in range(max_passes):
        changed = False
        out: list[Gate] = []
        for g in gates:
            # Look back up to `window` gates in `out` while commuting.
            cancelled = False
            limit = max(0, len(out) - window)
            for idx in range(len(out) - 1, limit - 1, -1):
                if out[idx] == g:
                    # Cancel `out[idx]` and `g` (since `g` commuted past `out[idx+1:]`).
                    del out[idx]
                    cancelled = True
                    changed = True
                    break
                if not g.commutes_with(out[idx]):
                    break
            if not cancelled:
                out.append(g)
        gates = out
        if not changed:
            break
    return Circuit(n_wires=circuit.n_wires, gates=gates)


def simplify_two_gate_merges(circuit: Circuit) -> Circuit:
    """Merge adjacent complementary 2-control Toffoli pairs sharing target + one control.

    Specifically:
      (t ^= (c1 ^ p1) & (c2 ^ 0)) followed by (t ^= (c1 ^ p1) & (c2 ^ 1))
    simplifies to a single CNOT: (t ^= c1 ^ p1).
    """
    gates = list(circuit.gates)
    changed = True
    while changed:
        changed = False
        out: list[Gate] = []
        i = 0
        while i < len(gates):
            if i + 1 < len(gates):
                g1, g2 = gates[i], gates[i + 1]
                if g1 == g2:
                    i += 2
                    changed = True
                    continue
                if g1.target == g2.target and g1.num_controls == 2 and g2.num_controls == 2:
                    s1 = {(g1.c1, g1.p1), (g1.c2, g1.p2)}
                    s2 = {(g2.c1, g2.p1), (g2.c2, g2.p2)}
                    shared = s1 & s2
                    if len(shared) == 1:
                        (sc, sp) = next(iter(shared))
                        (d1c, d1p) = next(iter(s1 - shared))
                        (d2c, d2p) = next(iter(s2 - shared))
                        if d1c == d2c and d1p != d2p:
                            out.append(Gate(target=g1.target, c1=sc, p1=sp))
                            i += 2
                            changed = True
                            continue
            out.append(gates[i])
            i += 1
        gates = out
    return Circuit(n_wires=circuit.n_wires, gates=gates)


@dataclass(slots=True)
class ResynthesisResult:
    """Compression and post-resynthesis exposure metrics."""

    original_gates: int
    simplified_gates: int
    compression_ratio: float
    pre_direct_exposed: int
    post_direct_exposed: int
    pre_affine_exposed: int
    post_affine_exposed: int
    deeper_births: int
    elapsed_sec: float


def run_resynthesis_attack(
    secret: Circuit,
    obf: ObfuscatedCircuit,
    window: int = 64,
    pre_census: CensusResult | None = None,
    seed: int = 31415,
) -> ResynthesisResult:
    """Run sliding-window commutation cancellation + peephole merge and measure re-exposure."""
    t0 = time.perf_counter()
    c1 = simplify_commuting_cancellations(obf.circuit, window=window, max_passes=8)
    c2 = simplify_two_gate_merges(c1)
    c3 = simplify_commuting_cancellations(c2, window=window, max_passes=4)

    simplified_obf = ObfuscatedCircuit(
        name=f"{obf.name}_resynth",
        circuit=c3,
        n_logical=obf.n_logical,
        answer_slice=obf.answer_slice,
        metadata=dict(obf.metadata),
    )

    pre = pre_census if pre_census is not None else run_affine_census(secret, obf, seed=seed)
    post = run_affine_census(secret, simplified_obf, seed=seed)

    orig_len = len(obf.circuit)
    simp_len = len(c3)
    ratio = simp_len / orig_len if orig_len > 0 else 1.0

    return ResynthesisResult(
        original_gates=orig_len,
        simplified_gates=simp_len,
        compression_ratio=ratio,
        pre_direct_exposed=pre.direct_exposed,
        post_direct_exposed=post.direct_exposed,
        pre_affine_exposed=pre.affine_exposed,
        post_affine_exposed=post.affine_exposed,
        deeper_births=post.deeper_births,
        elapsed_sec=time.perf_counter() - t0,
    )
