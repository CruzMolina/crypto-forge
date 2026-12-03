"""Attack 1: Direct and GF(2) Affine Cut Census (exact Local-Mixing exposure metric).

For every internal birth c_j(x) of the secret circuit C (excluding final wire outputs
and boundary births already affine in public inputs/outputs), tests across sampled cuts t
of the published circuit G whether c_j(x) is:
  - directly exposed: w_i(t, x) == c_j(x) ^ b for some live wire i and constant b in {0, 1}
  - affinely exposed: c_j(x) in span_{GF(2)}{1, w_0(t, x), ..., w_{W-1}(t, x)}

All candidate identities are re-verified on an independent validation batch to guarantee
zero false positives.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from crypto_forge.circuit import ALL_ONES, Circuit, random_bitsliced_inputs
from crypto_forge.obfuscator import ObfuscatedCircuit


def _first_nonzero_bit(row: np.ndarray) -> tuple[int, int] | None:
    """Return `(word_idx, bit_pos)` of the lowest set bit in uint64 row, or None if zero."""
    nz = np.flatnonzero(row)
    if nz.size == 0:
        return None
    w = int(nz[0])
    val = int(row[w])
    # Isolate lowest set bit position: (val & -val).bit_length() - 1
    b = (val & -val).bit_length() - 1
    return w, b


class GF2RowSpace:
    """Incremental GF(2) row-basis on packed uint64 bit-vectors, tracking linear combinations."""

    def __init__(self, n_words: int) -> None:
        self.n_words = n_words
        self.pivots: list[tuple[int, np.uint64]] = []  # (word_idx, single_bit_mask)
        self.basis: list[np.ndarray] = []
        self.coeffs: list[int] = []  # Python int bitmask of original feature indices

    def add_vectors(self, matrix: np.ndarray) -> None:
        """Insert rows of `matrix` (shape `(n_rows, n_words)` uint64) into the row basis."""
        n_rows = matrix.shape[0]
        for idx in range(n_rows):
            v = matrix[idx].copy()
            c = 1 << idx
            for (pw, pm), brow, bc in zip(self.pivots, self.basis, self.coeffs):
                if v[pw] & pm:
                    v ^= brow
                    c ^= bc
            pos = _first_nonzero_bit(v)
            if pos is not None:
                pw, pb = pos
                self.pivots.append((pw, np.uint64(1 << pb)))
                self.basis.append(v)
                self.coeffs.append(c)

    @property
    def rank(self) -> int:
        return len(self.basis)

    def express_if_in_span(self, target: np.ndarray) -> int | None:
        """Return feature bitmask `c` such that XOR_{i in c} row_i == target, or None."""
        v = target.copy()
        c = 0
        for (pw, pm), brow, bc in zip(self.pivots, self.basis, self.coeffs):
            if v[pw] & pm:
                v ^= brow
                c ^= bc
        if np.any(v):
            return None
        return c


def verify_linear_combination(
    features_val: np.ndarray, target_val: np.ndarray, coeff_mask: int
) -> bool:
    """Re-verify a discovered GF(2) linear identity on an independent validation batch."""
    acc = np.zeros_like(target_val)
    m = coeff_mask
    while m:
        lsb = m & -m
        idx = lsb.bit_length() - 1
        acc ^= features_val[idx]
        m ^= lsb
    return bool(np.array_equal(acc, target_val))


def _deg2_basis(wires: np.ndarray) -> np.ndarray:
    """Build all degree-<=2 GF(2) monomials `{1} U {w_i} U {w_i & w_j}` from `wires`."""
    w, b = wires.shape
    out = np.empty((1 + w + w * (w - 1) // 2, b), dtype=np.uint64)
    out[0] = ALL_ONES
    out[1 : 1 + w] = wires
    pos = 1 + w
    for i in range(w - 1):
        rem = w - i - 1
        out[pos : pos + rem] = wires[i] & wires[i + 1 :]
        pos += rem
    return out


def filter_deeper_births(
    secret: Circuit,
    x_train: np.ndarray,
    x_val: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[int], int]:
    """Return `(deeper_train, deeper_val, deeper_indices, total_internal_births)`.

    Excludes boundary births that are already degree-<=2 polynomials in the public
    inputs `x` or the public outputs `C(x)` (matching Local-Mixing §1.3's definition
    of deeper internal values).
    """
    births_tr, gate_idxs = secret.internal_births(x_train)
    births_va, _ = secret.internal_births(x_val)
    total = births_tr.shape[0]
    if total == 0:
        return births_tr, births_va, [], 0

    y_tr = secret.eval_bitsliced(x_train)
    y_va = secret.eval_bitsliced(x_val)

    # Boundary spans: degree <= 2 in public inputs x, OR degree <= 2 in public outputs C(x).
    in_tr, in_va = _deg2_basis(x_train), _deg2_basis(x_val)
    out_tr, out_va = _deg2_basis(y_tr), _deg2_basis(y_va)
    in_space = GF2RowSpace(x_train.shape[1])
    in_space.add_vectors(in_tr)
    out_space = GF2RowSpace(x_train.shape[1])
    out_space.add_vectors(out_tr)

    keep: list[int] = []
    for i in range(total):
        c_in = in_space.express_if_in_span(births_tr[i])
        if c_in is not None and verify_linear_combination(in_va, births_va[i], c_in):
            continue
        c_out = out_space.express_if_in_span(births_tr[i])
        if c_out is not None and verify_linear_combination(out_va, births_va[i], c_out):
            continue
        keep.append(i)

    if not keep:
        empty_tr = np.zeros((0, x_train.shape[1]), dtype=np.uint64)
        empty_va = np.zeros((0, x_val.shape[1]), dtype=np.uint64)
        return empty_tr, empty_va, [], total
    return births_tr[keep], births_va[keep], [gate_idxs[i] for i in keep], total


@dataclass(slots=True)
class CensusResult:
    """Results of a direct + GF(2) affine cut census across an obfuscated circuit."""

    total_internal_births: int
    deeper_births: int
    direct_exposed: int
    affine_exposed: int
    cuts_checked: int
    width: int
    elapsed_sec: float

    @property
    def direct_rate(self) -> float:
        return self.direct_exposed / self.deeper_births if self.deeper_births else 0.0

    @property
    def affine_rate(self) -> float:
        return self.affine_exposed / self.deeper_births if self.deeper_births else 0.0


def run_affine_census(
    secret: Circuit,
    obf: ObfuscatedCircuit,
    n_cuts: int = 32,
    n_samples: int | None = None,
    seed: int = 1337,
) -> CensusResult:
    """Run direct + GF(2) affine cut census on `obf` against deeper births of `secret`."""
    t0 = time.perf_counter()
    width = obf.circuit.n_wires
    # Ensure well over W + 64 samples so false-positive probability is negligible (< 2^-64).
    samples = n_samples if n_samples is not None else max(256, ((width + 128 + 63) // 64) * 64)
    val_samples = 256

    x_tr = random_bitsliced_inputs(secret.n_wires, samples, seed=seed)
    x_va = random_bitsliced_inputs(secret.n_wires, val_samples, seed=seed + 99991)

    deeper_tr, deeper_va, _, total_births = filter_deeper_births(secret, x_tr, x_va)
    n_deeper = deeper_tr.shape[0]
    if n_deeper == 0:
        return CensusResult(
            total_internal_births=total_births,
            deeper_births=0,
            direct_exposed=0,
            affine_exposed=0,
            cuts_checked=0,
            width=width,
            elapsed_sec=time.perf_counter() - t0,
        )

    m = len(obf.circuit)
    if m <= n_cuts:
        cut_positions = list(range(1, m + 1))
    else:
        cut_positions = sorted({int(round(i * m / n_cuts)) for i in range(1, n_cuts + 1)})

    snaps_tr = obf.circuit.trace_cuts(x_tr, cut_positions)
    snaps_va = obf.circuit.trace_cuts(x_va, cut_positions)

    direct_found = np.zeros(n_deeper, dtype=bool)
    affine_found = np.zeros(n_deeper, dtype=bool)

    ones_tr = np.full((1, x_tr.shape[1]), ALL_ONES, dtype=np.uint64)
    ones_va = np.full((1, x_va.shape[1]), ALL_ONES, dtype=np.uint64)

    for (_, state_tr), (_, state_va) in zip(snaps_tr, snaps_va):
        if np.all(direct_found) and np.all(affine_found):
            break

        # 1. Direct exposure check: w_i == b_j or ~w_i == b_j.
        # Map bytes of each wire (and its complement) for O(W + B) lookup.
        wire_map: dict[bytes, tuple[int, bool]] = {}
        for w in range(width):
            wire_map[state_tr[w].tobytes()] = (w, False)
            wire_map[(state_tr[w] ^ ALL_ONES).tobytes()] = (w, True)

        for j in range(n_deeper):
            if not direct_found[j]:
                hit = wire_map.get(deeper_tr[j].tobytes())
                if hit is not None:
                    w, neg = hit
                    cand = state_va[w] ^ ALL_ONES if neg else state_va[w]
                    if np.array_equal(cand, deeper_va[j]):
                        direct_found[j] = True
                        affine_found[j] = True

        # 2. Affine GF(2) span check for remaining unexposed births.
        remaining = np.flatnonzero(~affine_found)
        if remaining.size == 0:
            continue

        feat_tr = np.vstack([ones_tr, state_tr])
        feat_va = np.vstack([ones_va, state_va])
        space = GF2RowSpace(x_tr.shape[1])
        space.add_vectors(feat_tr)

        for j in remaining:
            coeff = space.express_if_in_span(deeper_tr[int(j)])
            if coeff is not None and verify_linear_combination(feat_va, deeper_va[int(j)], coeff):
                affine_found[int(j)] = True

    return CensusResult(
        total_internal_births=total_births,
        deeper_births=n_deeper,
        direct_exposed=int(np.sum(direct_found)),
        affine_exposed=int(np.sum(affine_found)),
        cuts_checked=len(cut_positions),
        width=width,
        elapsed_sec=time.perf_counter() - t0,
    )
