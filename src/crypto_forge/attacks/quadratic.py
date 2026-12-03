"""Attack 2: Degree-2 Tensor-Power GF(2) Gaussian Elimination (Vitalik's tensor-power attack).

At a cut t of a W-wire published circuit, builds the full degree-<=2 monomial basis over GF(2):
    { 1 }  U  { w_i }  U  { w_i & w_j : 0 <= i < j < W }
of dimension M(W, 2) = 1 + W + W*(W - 1)/2, reduces it via packed-uint64 GF(2) Gaussian
elimination, and tests whether hidden internal births of C lie in the degree-2 algebraic span.

Also provides `time_tensor_elim` to measure exact wall-clock scaling of degree-d tensor-power
Gaussian elimination as width W grows, testing Vitalik's bigkey width-security threshold.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np

from crypto_forge.attacks.census import (
    GF2RowSpace,
    filter_deeper_births,
    verify_linear_combination,
)
from crypto_forge.circuit import ALL_ONES, Circuit, random_bitsliced_inputs
from crypto_forge.obfuscator import ObfuscatedCircuit


def build_degree2_features(state: np.ndarray) -> np.ndarray:
    """Build all `1 + W + W*(W-1)/2` degree-<=2 GF(2) monomials from `state` `(W, B)` uint64."""
    w, b = state.shape
    n_pairs = w * (w - 1) // 2
    out = np.empty((1 + w + n_pairs, b), dtype=np.uint64)
    out[0] = ALL_ONES
    out[1 : 1 + w] = state
    pos = 1 + w
    for i in range(w - 1):
        rem = w - i - 1
        out[pos : pos + rem] = state[i] & state[i + 1 :]
        pos += rem
    return out


def build_degree3_features(state: np.ndarray) -> np.ndarray:
    """Build all `1 + W + C(W,2) + C(W,3)` degree-<=3 GF(2) monomials from `state` `(W, B)`."""
    w, b = state.shape
    n_deg2 = 1 + w + w * (w - 1) // 2
    n_triples = w * (w - 1) * (w - 2) // 6
    out = np.empty((n_deg2 + n_triples, b), dtype=np.uint64)
    out[:n_deg2] = build_degree2_features(state)
    pos = n_deg2
    for i in range(w - 2):
        si = state[i]
        for j in range(i + 1, w - 1):
            sij = si & state[j]
            rem = w - j - 1
            out[pos : pos + rem] = sij & state[j + 1 :]
            pos += rem
    return out


def gf2_rank_packed_fast(matrix: np.ndarray) -> int:
    """Fast vectorized packed-uint64 GF(2) row-echelon elimination (returns rank).

    Eliminates pivot columns against ALL remaining rows in one NumPy slice XOR,
    giving accurate real-world CPU scaling for tensor-power Gaussian elimination.
    """
    mat = matrix.copy()
    n_rows, n_words = mat.shape
    rank = 0
    for w_idx in range(n_words):
        if rank >= n_rows:
            break
        col_word = mat[rank:, w_idx]
        if not np.any(col_word):
            continue
        for bit in range(64):
            if rank >= n_rows:
                break
            mask = np.uint64(1 << bit)
            hits = np.flatnonzero(mat[rank:, w_idx] & mask)
            if hits.size == 0:
                continue
            piv = rank + int(hits[0])
            if piv != rank:
                tmp = mat[rank].copy()
                mat[rank] = mat[piv]
                mat[piv] = tmp
            # Vectorized XOR into all subsequent rows having this bit set.
            if rank + 1 < n_rows:
                below = mat[rank + 1 :, w_idx] & mask
                rows_to_xor = np.flatnonzero(below)
                if rows_to_xor.size > 0:
                    mat[rank + 1 + rows_to_xor] ^= mat[rank]
            rank += 1
    return rank


@dataclass(slots=True)
class QuadraticResult:
    """Results of the degree-2 tensor-power algebraic cut attack."""

    deeper_births: int
    quadratic_exposed: int
    cuts_checked: int
    width: int
    monomials_per_cut: int
    avg_cut_sec: float
    total_sec: float

    @property
    def quadratic_rate(self) -> float:
        return self.quadratic_exposed / self.deeper_births if self.deeper_births else 0.0


def run_quadratic_attack(
    secret: Circuit,
    obf: ObfuscatedCircuit,
    n_cuts: int = 8,
    seed: int = 2026,
) -> QuadraticResult:
    """Test whether deeper internal births of `secret` lie in the degree-2 GF(2) span of cuts."""
    t0 = time.perf_counter()
    width = obf.circuit.n_wires
    n_monomials = 1 + width + width * (width - 1) // 2
    if secret.n_wires <= 20 and n_monomials >= (1 << secret.n_wires):
        raise ValueError(
            f"degree-2 feature space ({n_monomials}) saturates entire 2^{secret.n_wires} domain; "
            f"increase logical input width n"
        )
    # Need > n_monomials samples to avoid spurious linear dependencies.
    samples = ((n_monomials + 128 + 63) // 64) * 64
    val_samples = 256

    x_tr = random_bitsliced_inputs(secret.n_wires, samples, seed=seed)
    x_va = random_bitsliced_inputs(secret.n_wires, val_samples, seed=seed + 77773)

    deeper_tr, deeper_va, _, _ = filter_deeper_births(secret, x_tr, x_va)
    n_deeper = deeper_tr.shape[0]
    if n_deeper == 0:
        return QuadraticResult(
            deeper_births=0,
            quadratic_exposed=0,
            cuts_checked=0,
            width=width,
            monomials_per_cut=n_monomials,
            avg_cut_sec=0.0,
            total_sec=time.perf_counter() - t0,
        )

    m = len(obf.circuit)
    # Sample interior cuts across the active compute region (15% .. 85% of circuit).
    if m <= n_cuts:
        cut_positions = list(range(1, m + 1))
    else:
        cut_positions = sorted(
            {max(1, min(m, int(round((0.15 + 0.70 * i / max(1, n_cuts - 1)) * m)))) for i in range(n_cuts)}
        )

    snaps_tr = obf.circuit.trace_cuts(x_tr, cut_positions)
    snaps_va = obf.circuit.trace_cuts(x_va, cut_positions)

    exposed = np.zeros(n_deeper, dtype=bool)
    cut_times: list[float] = []

    for (_, state_tr), (_, state_va) in zip(snaps_tr, snaps_va):
        remaining = np.flatnonzero(~exposed)
        if remaining.size == 0:
            break
        tc = time.perf_counter()
        feat_tr = build_degree2_features(state_tr)
        feat_va = build_degree2_features(state_va)
        space = GF2RowSpace(x_tr.shape[1])
        space.add_vectors(feat_tr)
        for j in remaining:
            coeff = space.express_if_in_span(deeper_tr[int(j)])
            if coeff is not None and verify_linear_combination(feat_va, deeper_va[int(j)], coeff):
                exposed[int(j)] = True
        cut_times.append(time.perf_counter() - tc)

    return QuadraticResult(
        deeper_births=n_deeper,
        quadratic_exposed=int(np.sum(exposed)),
        cuts_checked=len(cut_times),
        width=width,
        monomials_per_cut=n_monomials,
        avg_cut_sec=float(np.mean(cut_times)) if cut_times else 0.0,
        total_sec=time.perf_counter() - t0,
    )


def time_tensor_elim(width: int, degree: int, seed: int = 42) -> dict[str, float | int]:
    """Benchmark exact single-cut tensor-power GF(2) Gaussian elimination at `(width, degree)`.

    Returns monomial dimension `M`, sample count `S`, measured rank, and wall time in seconds.
    """
    if degree == 1:
        n_mon = 1 + width
    elif degree == 2:
        n_mon = 1 + width + math.comb(width, 2)
    elif degree == 3:
        n_mon = 1 + width + math.comb(width, 2) + math.comb(width, 3)
    else:
        raise ValueError("degree must be 1, 2, or 3")

    n_samples = ((n_mon + 64 + 63) // 64) * 64
    state = random_bitsliced_inputs(width, n_samples, seed=seed)

    t0 = time.perf_counter()
    if degree == 1:
        ones = np.full((1, state.shape[1]), ALL_ONES, dtype=np.uint64)
        feats = np.vstack([ones, state])
    elif degree == 2:
        feats = build_degree2_features(state)
    else:
        feats = build_degree3_features(state)
    t_build = time.perf_counter() - t0

    t1 = time.perf_counter()
    rank = gf2_rank_packed_fast(feats)
    t_elim = time.perf_counter() - t1

    return {
        "width": width,
        "degree": degree,
        "monomials": n_mon,
        "samples": n_samples,
        "rank": rank,
        "build_sec": t_build,
        "elim_sec": t_elim,
        "total_sec": t_build + t_elim,
    }
