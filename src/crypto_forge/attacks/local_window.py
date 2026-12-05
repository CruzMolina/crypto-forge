"""Attack 5: Active-Wire Local-Window & Dependency-Sliced Cubic GF(2) Attack.

Directly tests whether global circuit width W actually stops algebraic degree-d attacks:
  - A global degree-3 tensor-power attack costs O(C(W, 3)^3) = O(W^9).
  - An active-wire local-window attacker (`mode="window"`) scans the published circuit with
    a sliding window G[start:end] of L gates, skips pure seeding/scrambling noise via a
    black-box multi-write target filter, collects only the k_win active wires touched inside
    that window, and runs degree-d GF(2) elimination on those k_win wires (cost O(k_win^(3d)),
    completely independent of global width W!).
  - A dependency-cone attacker (`mode="cone"`) goes one step further: inside G[start:end],
    for each repeatedly written wire t, it computes the backward dataflow dependency cone
    `cone(t)` of size k_cone <= k_win, peeling away interleaved but algebraically uncoupled
    decoy cover circuits.
"""

from __future__ import annotations

import math
import time
from collections import Counter
from dataclasses import dataclass
from typing import Literal

import numpy as np

from crypto_forge.attacks.census import filter_deeper_births, verify_linear_combination
from crypto_forge.attacks.quadratic import build_degree2_features, build_degree3_features
from crypto_forge.circuit import ALL_ONES, Circuit, random_bitsliced_inputs
from crypto_forge.obfuscator import ObfuscatedCircuit

WindowMode = Literal["window", "cone", "pair_cone"]


def monomial_count(k: int, degree: int) -> int:
    """Dimension of the GF(2) polynomial basis of degree <= `degree` on `k` wires."""
    return sum(math.comb(k, r) for r in range(min(k, degree) + 1))


def extract_window_active_wires(circuit: Circuit, start: int, end: int) -> list[int]:
    """Return sorted distinct wires touched (as target or control) in `circuit[start:end]`."""
    active: set[int] = set()
    for g in circuit.gates[start:end]:
        active.add(g.target)
        if g.c1 >= 0:
            active.add(g.c1)
        if g.c2 >= 0:
            active.add(g.c2)
    return sorted(active)


def extract_target_backward_cones(
    circuit: Circuit,
    start: int,
    end: int,
    min_target_writes: int = 2,
) -> list[list[int]]:
    """Compute backward dependency cones for repeatedly written targets in `circuit[start:end]`.

    For each wire `t` written at least `min_target_writes` times in `[start, end)`, scans
    `circuit[start:end]` backwards: whenever a gate writes to a wire in `cone`, its control
    wires are added to `cone`. This isolates one logical fire's algebraic support from
    interleaved decoy gates that do not write into `cone`.
    """
    gates = circuit.gates[start:end]
    counts = Counter(g.target for g in gates)
    targets = sorted(t for t, c in counts.items() if c >= min_target_writes)
    if not targets:
        targets = sorted(counts.keys())

    raw_cones: list[frozenset[int]] = []
    for t in targets:
        cone: set[int] = {t}
        for g in reversed(gates):
            if g.target in cone:
                if g.c1 >= 0:
                    cone.add(g.c1)
                if g.c2 >= 0:
                    cone.add(g.c2)
        if len(cone) >= 3:
            raw_cones.append(frozenset(cone))

    unique = sorted(set(raw_cones), key=lambda s: (len(s), sorted(s)))
    return [sorted(c) for c in unique]


def _build_features(sub_state: np.ndarray, degree: int) -> np.ndarray:
    if degree == 1:
        ones = np.full((1, sub_state.shape[1]), ALL_ONES, dtype=np.uint64)
        return np.vstack([ones, sub_state])
    if degree == 2:
        return build_degree2_features(sub_state)
    if degree == 3:
        return build_degree3_features(sub_state)
    raise ValueError("degree must be 1, 2, or 3")


def _check_targets_in_span_fast(
    feat_tr: np.ndarray,
    feat_va: np.ndarray,
    targets_tr: np.ndarray,
    targets_va: np.ndarray,
    remaining_indices: np.ndarray,
) -> list[int]:
    """Vectorized packed-uint64 GF(2) elimination testing which remaining targets lie in span(feat_tr).

    Returns indices (from `remaining_indices`) whose recovered linear combination over `feat_tr`
    also matches identically on the independent validation set `feat_va`.
    """
    n_feat, n_words = feat_tr.shape
    n_rem = int(remaining_indices.size)
    if n_feat == 0 or n_rem == 0:
        return []

    n_coeff_words = (n_feat + 63) // 64
    mat = feat_tr.copy()
    coeffs = np.zeros((n_feat, n_coeff_words), dtype=np.uint64)
    idx_arr = np.arange(n_feat, dtype=np.int64)
    coeffs[idx_arr, idx_arr >> 6] = np.uint64(1) << (idx_arr & 63).astype(np.uint64)

    t_mat = targets_tr[remaining_indices].copy()
    t_coeffs = np.zeros((n_rem, n_coeff_words), dtype=np.uint64)

    rank = 0
    for w_idx in range(n_words):
        if rank >= n_feat:
            break
        if not np.any(mat[rank:, w_idx]):
            continue
        for bit in range(64):
            if rank >= n_feat:
                break
            mask = np.uint64(1 << bit)
            hits = np.flatnonzero(mat[rank:, w_idx] & mask)
            if hits.size == 0:
                continue
            piv = rank + int(hits[0])
            if piv != rank:
                mat[[rank, piv]] = mat[[piv, rank]]
                coeffs[[rank, piv]] = coeffs[[piv, rank]]

            piv_row = mat[rank]
            piv_coeff = coeffs[rank]

            if rank + 1 < n_feat:
                below = np.flatnonzero(mat[rank + 1 :, w_idx] & mask)
                if below.size > 0:
                    mat[rank + 1 + below] ^= piv_row
                    coeffs[rank + 1 + below] ^= piv_coeff

            t_hits = np.flatnonzero(t_mat[:, w_idx] & mask)
            if t_hits.size > 0:
                t_mat[t_hits] ^= piv_row
                t_coeffs[t_hits] ^= piv_coeff

            rank += 1

    in_span = np.flatnonzero(~np.any(t_mat, axis=1))
    recovered: list[int] = []
    for pos in in_span:
        c_int = 0
        row_c = t_coeffs[int(pos)]
        for cw in range(n_coeff_words):
            val = int(row_c[cw])
            if val:
                c_int |= val << (64 * cw)
        orig_j = int(remaining_indices[int(pos)])
        if verify_linear_combination(feat_va, targets_va[orig_j], c_int):
            recovered.append(orig_j)
    return recovered


@dataclass(slots=True)
class LocalWindowResult:
    """Results of an active-wire local-window or dependency-cone algebraic attack."""

    mode: WindowMode
    degree: int
    window_len: int
    width: int
    global_monomials: int
    deeper_births: int
    recovered_births: int
    windows_scanned: int
    total_candidate_windows: int
    circuit_coverage_frac: float
    subsets_tested: int
    subsets_within_budget: int
    subsets_exceeded_budget: int
    min_k: int
    median_k: float
    median_max_cone_k: float
    p90_k: float
    max_k: int
    median_local_monomials: int
    algebraic_reduction_ratio: float
    elapsed_sec: float

    @property
    def recovery_rate(self) -> float:
        return self.recovered_births / self.deeper_births if self.deeper_births else 0.0


def _select_candidate_windows(
    circuit: Circuit,
    window_len: int,
    stride: int,
    min_repeat_writes: int = 3,
    max_windows: int | None = 80,
) -> tuple[list[tuple[int, int]], int]:
    """Black-box scan selecting windows with repeated target writes (compiled fire signature).

    Skips uniform random band-seeding and closing-scramble regions without needing any secret
    knowledge of circuit layout. Pass `max_windows=None` to scan 100% of candidate windows.
    """
    m = len(circuit)
    eff_win = min(window_len, m)
    step = max(1, stride)
    candidates: list[tuple[int, int]] = []
    for start in range(0, max(1, m - eff_win + 1), step):
        end = min(m, start + eff_win)
        counts = Counter(g.target for g in circuit.gates[start:end])
        if counts and max(counts.values()) >= min_repeat_writes:
            candidates.append((start, end))

    if not candidates:
        candidates = [(s, min(m, s + eff_win)) for s in range(0, max(1, m - eff_win + 1), step)]

    total_candidates = len(candidates)
    if max_windows is not None and len(candidates) > max_windows:
        idxs = np.linspace(0, len(candidates) - 1, max_windows, dtype=int)
        candidates = [candidates[int(i)] for i in sorted(set(idxs.tolist()))]
    return candidates, total_candidates


def _window_coverage_frac(windows: list[tuple[int, int]], circuit_len: int) -> float:
    """Exact fraction of gate positions `[0, circuit_len)` covered by the union of `windows`."""
    if circuit_len <= 0 or not windows:
        return 0.0
    merged: list[tuple[int, int]] = []
    for s, e in sorted(windows):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    covered = sum(e - s for s, e in merged)
    return min(1.0, covered / circuit_len)


def run_local_window_attack(
    secret: Circuit,
    obf: ObfuscatedCircuit,
    degree: int = 3,
    window_len: int = 44,
    stride: int | None = None,
    max_windows: int | None = 80,
    mode: WindowMode = "window",
    max_k: int = 24,
    exclude_input_degree: int | None = None,
    seed: int = 2026,
) -> LocalWindowResult:
    """Slide a window across `obf.circuit` and run degree-`degree` GF(2) elimination on local active wires.

    Parameters
    ----------
    mode:
        - `"window"`: take all wires touched in `G[start:end]` (size `k_win`).
        - `"cone"`: compute backward dependency cones per repeatedly written target in `G[start:end]` (size `k_cone`).
        - `"pair_cone"`: adaptive upgrade over `"cone"` that also tests pairwise unions
          `cone(t1) | cone(t2)` fitting within `max_k`, specifically targeting 2-share carrier
          constructions whose shares may appear in separate target cones within `[start, end)`.
    max_k:
        Maximum local wire subset size `k` for which the attacker runs GF(2) elimination
        (subsets with `k > max_k` are counted as exceeding budget).
    """
    t0 = time.perf_counter()
    width = obf.circuit.n_wires
    global_mon = monomial_count(width, degree)
    max_mon = monomial_count(max_k, degree)
    if secret.n_wires <= 20 and max_mon >= (1 << secret.n_wires):
        raise ValueError(
            f"local degree-{degree} basis at max_k={max_k} ({max_mon} monomials) saturates "
            f"2^{secret.n_wires}; increase secret.n_wires or lower max_k"
        )

    samples = ((max_mon + 128 + 63) // 64) * 64
    val_samples = 256

    x_tr = random_bitsliced_inputs(secret.n_wires, samples, seed=seed)
    x_va = random_bitsliced_inputs(secret.n_wires, val_samples, seed=seed + 77773)

    deeper_tr, deeper_va, _, _ = filter_deeper_births(secret, x_tr, x_va)
    if exclude_input_degree is not None and deeper_tr.shape[0] > 0:
        in_tr = _build_features(x_tr, exclude_input_degree)
        in_va = _build_features(x_va, exclude_input_degree)
        trivial = set(
            _check_targets_in_span_fast(
                in_tr, in_va, deeper_tr, deeper_va, np.arange(deeper_tr.shape[0], dtype=int)
            )
        )
        keep = np.array([i for i in range(deeper_tr.shape[0]) if i not in trivial], dtype=int)
        deeper_tr = deeper_tr[keep]
        deeper_va = deeper_va[keep]
    n_deeper = deeper_tr.shape[0]
    m = len(obf.circuit)
    eff_win = min(window_len, m)
    eff_stride = stride if stride is not None else max(1, eff_win // 2)

    windows, total_candidates = _select_candidate_windows(
        obf.circuit,
        window_len=eff_win,
        stride=eff_stride,
        min_repeat_writes=3,
        max_windows=max_windows,
    )
    coverage_frac = _window_coverage_frac(windows, m)
    cut_set = sorted({pos for s, e in windows for pos in (s, e) if 0 < pos <= m})
    snaps_tr = dict(obf.circuit.trace_cuts(x_tr, cut_set))
    snaps_va = dict(obf.circuit.trace_cuts(x_va, cut_set))

    exposed = np.zeros(n_deeper, dtype=bool)
    k_sizes: list[int] = []
    window_max_ks: list[int] = []
    within_budget = 0
    exceeded_budget = 0
    subsets_tested = 0
    tested_cache: set[tuple[int, tuple[int, ...]]] = set()

    for start, end in windows:
        if mode == "window":
            wire_subsets = [extract_window_active_wires(obf.circuit, start, end)]
        else:
            all_cones = extract_target_backward_cones(obf.circuit, start, end, min_target_writes=2)
            nontrivial = [c for c in all_cones if len(c) >= 5]
            if not nontrivial:
                nontrivial = all_cones
            maximal: list[list[int]] = []
            for c in sorted(nontrivial, key=len, reverse=True):
                c_set = set(c)
                if not any(c_set <= set(prev) for prev in maximal):
                    maximal.append(c)
            wire_subsets = maximal[:4]
            if mode == "pair_cone":
                # Also allow pairing smaller cones (len >= 3) that could hold split carrier shares.
                pair_pool = [c for c in all_cones if len(c) <= max_k]
                # Deduplicate maximal subsets within budget up to 8 candidates for pairwise union.
                pair_cands: list[list[int]] = []
                for c in sorted(pair_pool, key=len, reverse=True):
                    c_set = set(c)
                    if not any(c_set <= set(prev) for prev in pair_cands):
                        pair_cands.append(c)
                    if len(pair_cands) >= 8:
                        break
                seen_keys = {tuple(w) for w in wire_subsets}
                merged_pairs: list[list[int]] = []
                for i_c in range(len(pair_cands)):
                    s_i = set(pair_cands[i_c])
                    for j_c in range(i_c + 1, len(pair_cands)):
                        u = sorted(s_i | set(pair_cands[j_c]))
                        if len(u) <= max_k:
                            key = tuple(u)
                            if key not in seen_keys:
                                seen_keys.add(key)
                                merged_pairs.append(u)
                merged_pairs.sort(key=len, reverse=True)
                wire_subsets = wire_subsets + merged_pairs[:6]

        if wire_subsets:
            window_max_ks.append(max(len(w) for w in wire_subsets))

        for wires in wire_subsets:
            k = len(wires)
            k_sizes.append(k)
            if k > max_k:
                exceeded_budget += 1
                continue
            within_budget += 1
            remaining = np.flatnonzero(~exposed)
            if remaining.size == 0:
                continue

            wire_key = tuple(wires)
            for cut_pos in (start, end):
                if cut_pos not in snaps_tr:
                    continue
                if (cut_pos, wire_key) in tested_cache:
                    continue
                tested_cache.add((cut_pos, wire_key))
                remaining = np.flatnonzero(~exposed)
                if remaining.size == 0:
                    break
                sub_tr = snaps_tr[cut_pos][wires]
                sub_va = snaps_va[cut_pos][wires]
                feat_tr = _build_features(sub_tr, degree)
                feat_va = _build_features(sub_va, degree)
                subsets_tested += 1
                hits = _check_targets_in_span_fast(feat_tr, feat_va, deeper_tr, deeper_va, remaining)
                for j in hits:
                    exposed[j] = True

    if k_sizes:
        arr = np.array(k_sizes, dtype=float)
        min_k = int(np.min(arr))
        med_k = float(np.median(arr))
        p90_k = float(np.percentile(arr, 90))
        max_k_obs = int(np.max(arr))
        med_max_k = float(np.median(window_max_ks)) if window_max_ks else med_k
        med_local_mon = monomial_count(int(round(med_max_k)), degree)
    else:
        min_k = 0
        med_k = 0.0
        med_max_k = 0.0
        p90_k = 0.0
        max_k_obs = 0
        med_local_mon = 1

    red_ratio = (global_mon / med_local_mon) if med_local_mon > 0 else 1.0

    return LocalWindowResult(
        mode=mode,
        degree=degree,
        window_len=eff_win,
        width=width,
        global_monomials=global_mon,
        deeper_births=n_deeper,
        recovered_births=int(np.sum(exposed)),
        windows_scanned=len(windows),
        total_candidate_windows=total_candidates,
        circuit_coverage_frac=round(coverage_frac, 4),
        subsets_tested=subsets_tested,
        subsets_within_budget=within_budget,
        subsets_exceeded_budget=exceeded_budget,
        min_k=min_k,
        median_k=round(med_k, 2),
        median_max_cone_k=round(med_max_k, 2),
        p90_k=round(p90_k, 2),
        max_k=max_k_obs,
        median_local_monomials=med_local_mon,
        algebraic_reduction_ratio=round(red_ratio, 2),
        elapsed_sec=round(time.perf_counter() - t0, 3),
    )
