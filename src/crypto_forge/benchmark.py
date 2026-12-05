"""Reproducible benchmark suite for Crypto Forge."""

from __future__ import annotations

import csv
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from crypto_forge.attacks.census import run_affine_census
from crypto_forge.attacks.local_window import run_local_window_attack
from crypto_forge.attacks.quadratic import run_quadratic_attack, time_tensor_elim
from crypto_forge.attacks.resynthesis import run_resynthesis_attack
from crypto_forge.attacks.sat import run_sat_preimage_attack
from crypto_forge.circuit import Circuit, random_bitsliced_inputs, random_reversible_circuit
from crypto_forge.obfuscator import (
    ObfuscatedCircuit,
    obfuscate_interleaved_cover,
    obfuscate_local_mix,
    obfuscate_masked_band,
    obfuscate_parallel_cover,
    obfuscate_shared_expander,
)


def _baseline_obf(secret: Circuit) -> ObfuscatedCircuit:
    return ObfuscatedCircuit(
        name="raw",
        circuit=secret,
        n_logical=secret.n_wires,
        answer_slice=slice(0, secret.n_wires),
        metadata={
            "construction": "raw",
            "width": secret.n_wires,
            "mask_degree": 0,
            "mask_count": 0,
            "parallel_copies": 1,
            "gate_count": len(secret),
        },
    )


def verify_honest_slice_contract(secret: Circuit, obf: ObfuscatedCircuit, seed: int = 7) -> None:
    """Assert functional equivalence G(x, 0^{W-n})[ans] == C(x) on 512 random inputs."""
    x = random_bitsliced_inputs(secret.n_wires, 512, seed=seed)
    expected = secret.eval_bitsliced(x)
    actual = obf.eval_honest(x)
    if not np.array_equal(expected, actual):
        raise AssertionError(f"honest-slice contract violated by {obf.name}")


def run_exp1_exposure_phase_transition(
    n_wires: int = 14,
    n_gates: int = 44,
    seeds: tuple[int, ...] = (101, 202, 303),
) -> list[dict[str, Any]]:
    """Experiment 1: Direct, Affine (deg-1), Quadratic (deg-2), and Resynthesis exposure.

    Uses n=14 (2^14 = 16,384) so the degree-2 feature dimension M(W, 2) stays strictly
    below 2^n across all constructions (avoiding finite-domain saturation).
    """
    rows: list[dict[str, Any]] = []
    for seed in seeds:
        secret = random_reversible_circuit(n_wires, n_gates, seed=seed)
        variants: list[tuple[str, ObfuscatedCircuit]] = [
            ("raw", _baseline_obf(secret)),
            ("local_mix", obfuscate_local_mix(secret, seed=seed + 1)),
            (
                "mask_d1_k1",
                obfuscate_masked_band(secret, mask_degree=1, mask_count=1, band_wires=22, seed=seed + 2),
            ),
            (
                "mask_d2_k1",
                obfuscate_masked_band(secret, mask_degree=2, mask_count=1, band_wires=22, seed=seed + 3),
            ),
            (
                "mask_d2_k2",
                obfuscate_masked_band(secret, mask_degree=2, mask_count=2, band_wires=24, seed=seed + 4),
            ),
            (
                "mask_d3_k1",
                obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=24, seed=seed + 5),
            ),
            (
                "parallel_p2_d2",
                obfuscate_parallel_cover(secret, n_copies=2, mask_degree=2, mask_count=1, band_per_copy=14, seed=seed + 6),
            ),
            (
                "parallel_p2_d3",
                obfuscate_parallel_cover(secret, n_copies=2, mask_degree=3, mask_count=1, band_per_copy=14, seed=seed + 7),
            ),
        ]

        for label, obf in variants:
            verify_honest_slice_contract(secret, obf, seed=seed + 99)
            census = run_affine_census(secret, obf, n_cuts=24, seed=seed + 1000)
            quad = run_quadratic_attack(secret, obf, n_cuts=6, seed=seed + 2000)
            resynth = run_resynthesis_attack(secret, obf, window=64, pre_census=census, seed=seed + 3000)

            rows.append(
                {
                    "seed": seed,
                    "label": label,
                    "width": obf.circuit.n_wires,
                    "gates": len(obf.circuit),
                    "mask_degree": obf.metadata["mask_degree"],
                    "mask_count": obf.metadata["mask_count"],
                    "parallel_copies": obf.metadata["parallel_copies"],
                    "deeper_births": census.deeper_births,
                    "direct_exposed": census.direct_exposed,
                    "direct_rate": round(census.direct_rate, 4),
                    "affine_exposed": census.affine_exposed,
                    "affine_rate": round(census.affine_rate, 4),
                    "quad_exposed": quad.quadratic_exposed,
                    "quad_rate": round(quad.quadratic_rate, 4),
                    "quad_monomials": quad.monomials_per_cut,
                    "quad_avg_cut_sec": round(quad.avg_cut_sec, 4),
                    "resynth_gates": resynth.simplified_gates,
                    "compression_ratio": round(resynth.compression_ratio, 4),
                    "post_resynth_direct_rate": round(
                        resynth.post_direct_exposed / resynth.deeper_births if resynth.deeper_births else 0.0,
                        4,
                    ),
                    "post_resynth_affine_rate": round(
                        resynth.post_affine_exposed / resynth.deeper_births if resynth.deeper_births else 0.0,
                        4,
                    ),
                }
            )
    return rows


def run_exp2_tensor_power_scaling() -> dict[str, Any]:
    """Experiment 2: Empirical GF(2) tensor-power Gaussian elimination scaling vs width W."""
    sweeps = {
        1: [16, 32, 64, 128, 256],
        2: [16, 24, 32, 48, 64, 80, 96],
        3: [8, 12, 16, 20, 24, 28, 32],
    }
    measurements: list[dict[str, Any]] = []
    fits: dict[str, dict[str, float]] = {}

    for deg, widths in sweeps.items():
        deg_rows: list[dict[str, Any]] = []
        for w in widths:
            m = time_tensor_elim(width=w, degree=deg, seed=42 + deg * 100 + w)
            measurements.append(m)
            deg_rows.append(m)

        # Fit log10(elim_sec) = alpha * log10(W) + beta on the top 4 widths (asymptotic regime).
        tail = deg_rows[-4:]
        xs = np.array([math.log10(r["width"]) for r in tail], dtype=float)
        ys = np.array([math.log10(max(r["elim_sec"], 1e-9)) for r in tail], dtype=float)
        alpha, beta = np.polyfit(xs, ys, 1)

        # Also compute theoretical bit-operation count: M^3 / 3 bit-ops, where M = C(W, deg).
        # Find exact width W where M(W, deg)^3 / 3 >= 2^target_bits.
        def width_for_bitops(target_bits: int) -> int:
            lo, hi = deg + 1, 10**15
            while lo < hi:
                mid = (lo + hi) // 2
                m_val = sum(math.comb(mid, k) for k in range(deg + 1))
                bitops = (m_val ** 3) // 3
                if bitops.bit_length() - 1 >= target_bits:
                    hi = mid
                else:
                    lo = mid + 1
            return lo

        # Find width where extrapolated single-core M2 Pro wall-time hits 1 hour and 1 year.
        w_1hr = int(round(10 ** ((math.log10(3600.0) - beta) / alpha))) if alpha > 0 else 0
        w_1yr = int(round(10 ** ((math.log10(365.25 * 86400.0) - beta) / alpha))) if alpha > 0 else 0

        fits[f"deg_{deg}"] = {
            "empirical_exponent_alpha": round(float(alpha), 3),
            "theoretical_exponent": float(3 * deg),
            "intercept_beta": round(float(beta), 3),
            "width_1hr_m2pro": w_1hr,
            "width_1yr_m2pro": w_1yr,
            "width_2pow64_bitops": width_for_bitops(64),
            "width_2pow80_bitops": width_for_bitops(80),
            "width_2pow128_bitops": width_for_bitops(128),
        }

    return {"measurements": measurements, "fits": fits}


def run_exp3_sat_preimage_scaling(
    widths_n: tuple[int, ...] = (6, 8, 10, 12, 14),
    seeds: tuple[int, ...] = (11, 22, 33),
    conflict_budget: int = 100_000,
) -> list[dict[str, Any]]:
    """Experiment 3: CDCL SAT (CaDiCaL195) preimage inversion across constructions and widths."""
    rows: list[dict[str, Any]] = []
    for n in widths_n:
        n_gates = 3 * n  # proportional depth for clean scaling comparison
        for seed in seeds:
            secret = random_reversible_circuit(n, n_gates, seed=seed + 100 * n)
            rng = np.random.default_rng(seed + 500 * n)
            x_star = [int(b) for b in rng.integers(0, 2, size=n)]
            target = secret.eval_scalar(x_star)

            variants: list[tuple[str, ObfuscatedCircuit]] = [
                ("raw", _baseline_obf(secret)),
                ("local_mix", obfuscate_local_mix(secret, mix_pairs=n_gates, seed=seed + 1)),
                (
                    "mask_d1_k1",
                    obfuscate_masked_band(secret, mask_degree=1, mask_count=1, band_wires=max(14, 2 * n), seed=seed + 2),
                ),
                (
                    "mask_d2_k1",
                    obfuscate_masked_band(secret, mask_degree=2, mask_count=1, band_wires=max(14, 2 * n), seed=seed + 3),
                ),
                (
                    "mask_d3_k1",
                    obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=max(16, 2 * n), seed=seed + 4),
                ),
                (
                    "parallel_p2_d2",
                    obfuscate_parallel_cover(secret, n_copies=2, mask_degree=2, mask_count=1, band_per_copy=max(8, n), seed=seed + 5),
                ),
            ]

            for label, obf in variants:
                res = run_sat_preimage_attack(obf, target, conflict_budget=conflict_budget)
                rows.append(
                    {
                        "n_logical": n,
                        "n_secret_gates": n_gates,
                        "seed": seed,
                        "label": label,
                        "width": obf.circuit.n_wires,
                        "obf_gates": len(obf.circuit),
                        "cnf_vars": res.n_vars,
                        "cnf_clauses": res.n_clauses,
                        "status": res.status,
                        "valid_preimage": res.recovered_matches_target,
                        "conflicts": res.conflicts,
                        "decisions": res.decisions,
                        "propagations": res.propagations,
                        "solve_sec": round(res.solve_sec, 5),
                    }
                )
    return rows


def run_exp4_local_window_scaling(
    n_wires: int = 16,
    n_gates: int = 36,
    seeds: tuple[int, ...] = (101, 202, 303),
    max_k: int = 24,
    max_windows: int = 60,
) -> dict[str, list[dict[str, Any]]]:
    """Experiment 4: Active-Wire Local-Window & Dependency-Cone Cubic Attack Scaling.

    Part 4A (Width Illusion): Sweeps global width W in {64, 96, 128, 192, 256} on degree-3
    masked circuits (`mask_d3_k1`), testing whether width alone stops local algebraic extraction.

    Part 4B (Interleaving & Coupling Frontier): At P=4 parallel cover circuits (degree-3 masks),
    compares `whole_fire`, `unit_uncoupled`, and `unit_coupled` across coupling densities
    c in {1, 2, 4, 6}, measuring k_win vs k_cone, recovery rates, and gate overhead.
    """
    width_rows: list[dict[str, Any]] = []
    coupling_rows: list[dict[str, Any]] = []

    for seed in seeds:
        secret = random_reversible_circuit(n_wires, n_gates, seed=seed)

        # Part 4A: Width sweep on mask_d3_k1 (W = 2*16 + band_wires)
        for band_wires in (32, 64, 96, 160, 224):
            obf = obfuscate_masked_band(
                secret,
                mask_degree=3,
                mask_count=1,
                band_wires=band_wires,
                seed=seed + band_wires,
            )
            verify_honest_slice_contract(secret, obf, seed=seed + 55)
            rw = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="window", max_k=max_k, seed=seed + 4000
            )
            rc = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="cone", max_k=max_k, seed=seed + 4000
            )
            width_rows.append(
                {
                    "seed": seed,
                    "width": obf.circuit.n_wires,
                    "band_wires": band_wires,
                    "gates": len(obf.circuit),
                    "global_monomials": rw.global_monomials,
                    "deeper_births": rc.deeper_births,
                    "win_median_k": rw.median_max_cone_k,
                    "win_recovery_rate": round(rw.recovery_rate, 4),
                    "win_sec": rw.elapsed_sec,
                    "cone_median_max_k": rc.median_max_cone_k,
                    "cone_p90_k": rc.p90_k,
                    "cone_local_monomials": rc.median_local_monomials,
                    "cone_reduction_ratio": rc.algebraic_reduction_ratio,
                    "cone_recovery_rate": round(rc.recovery_rate, 4),
                    "cone_sec": rc.elapsed_sec,
                }
            )

        # Part 4B: Parallel cover P=4 interleaving & cross-slot coupling frontier
        configs = [
            ("whole_fire", "whole_fire", 0),
            ("unit_uncoupled", "unit_uncoupled", 0),
            ("unit_coupled_c1", "unit_coupled", 1),
            ("unit_coupled_c2", "unit_coupled", 2),
            ("unit_coupled_c4", "unit_coupled", 4),
            ("unit_coupled_c6", "unit_coupled", 6),
        ]
        for label, mode_name, coup in configs:
            obf = obfuscate_interleaved_cover(
                secret,
                n_copies=4,
                mask_degree=3,
                mask_count=1,
                interleave_mode=mode_name,
                coupling_per_unit=coup,
                seed=seed + 700 + coup,
            )
            verify_honest_slice_contract(secret, obf, seed=seed + 88)
            rw = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="window", max_k=max_k, seed=seed + 5000
            )
            rc = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="cone", max_k=max_k, seed=seed + 5000
            )
            coupling_rows.append(
                {
                    "seed": seed,
                    "label": label,
                    "interleave_mode": mode_name,
                    "coupling_per_unit": coup,
                    "width": obf.circuit.n_wires,
                    "gates": len(obf.circuit),
                    "gate_overhead": round(len(obf.circuit) / len(secret), 2),
                    "global_monomials": rw.global_monomials,
                    "deeper_births": rc.deeper_births,
                    "win_median_k": rw.median_max_cone_k,
                    "win_recovery_rate": round(rw.recovery_rate, 4),
                    "cone_median_max_k": rc.median_max_cone_k,
                    "cone_p90_k": rc.p90_k,
                    "cone_exceeded_frac": round(
                        rc.subsets_exceeded_budget / max(1, rc.subsets_within_budget + rc.subsets_exceeded_budget), 4
                    ),
                    "cone_recovery_rate": round(rc.recovery_rate, 4),
                    "cone_sec": rc.elapsed_sec,
                }
            )

    return {"width_illusion": width_rows, "coupling_frontier": coupling_rows}


def run_exp4c_tail_closing(
    n_wires: int = 16,
    n_gates: int = 36,
    seeds: tuple[int, ...] = (101, 202, 303),
    max_k: int = 24,
    max_windows: int = 60,
) -> list[dict[str, Any]]:
    """Experiment 4C: Testing whether dynamic mask rotation and/or K=2 cubic multi-masks
    close the residual 3-7% dependency-cone recovery tail observed in Experiment 4B.
    """
    rows: list[dict[str, Any]] = []
    for seed in seeds:
        secret = random_reversible_circuit(n_wires, n_gates, seed=seed)
        configs = [
            # (label, n_copies, mask_count, mode, coupling, refresh_interval)
            ("d3_k2_p1", 1, 2, "whole_fire", 0, 0),
            ("coupled_c2_k1_r6", 4, 1, "unit_coupled", 2, 6),
            ("coupled_c2_k2_r0", 4, 2, "unit_coupled", 2, 0),
            ("coupled_c2_k2_r6", 4, 2, "unit_coupled", 2, 6),
        ]
        for label, n_copies, k_cnt, mode_name, coup, refresh in configs:
            if n_copies == 1:
                obf = obfuscate_masked_band(
                    secret,
                    mask_degree=3,
                    mask_count=k_cnt,
                    band_wires=36,
                    seed=seed + 900,
                )
            else:
                obf = obfuscate_interleaved_cover(
                    secret,
                    n_copies=n_copies,
                    mask_degree=3,
                    mask_count=k_cnt,
                    interleave_mode=mode_name,
                    coupling_per_unit=coup,
                    mask_refresh_interval=refresh,
                    seed=seed + 900 + k_cnt * 10 + refresh,
                )
            verify_honest_slice_contract(secret, obf, seed=seed + 199)
            rw = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="window", max_k=max_k, seed=seed + 6000
            )
            rc = run_local_window_attack(
                secret, obf, degree=3, window_len=44, max_windows=max_windows, mode="cone", max_k=max_k, seed=seed + 6000
            )
            rows.append(
                {
                    "seed": seed,
                    "label": label,
                    "parallel_copies": n_copies,
                    "mask_count": k_cnt,
                    "coupling_per_unit": coup,
                    "mask_refresh_interval": refresh,
                    "width": obf.circuit.n_wires,
                    "gates": len(obf.circuit),
                    "gate_overhead": round(len(obf.circuit) / len(secret), 2),
                    "deeper_births": rc.deeper_births,
                    "win_median_k": rw.median_max_cone_k,
                    "win_recovery_rate": round(rw.recovery_rate, 4),
                    "cone_median_max_k": rc.median_max_cone_k,
                    "cone_p90_k": rc.p90_k,
                    "cone_exceeded_frac": round(
                        rc.subsets_exceeded_budget / max(1, rc.subsets_within_budget + rc.subsets_exceeded_budget), 4
                    ),
                    "cone_recovery_rate": round(rc.recovery_rate, 4),
                    "cone_sec": rc.elapsed_sec,
                }
            )
    return rows


def _eval_exp4d_task(task: tuple[int, str, int, int, int, int, int, int, int]) -> dict[str, Any]:
    """Worker evaluating one `(seed, config, window_len)` full-coverage stress-test point."""
    seed, label, n_wires, n_gates, n_copies, k_cnt, coup, refresh, win_len = task
    secret = random_reversible_circuit(n_wires, n_gates, seed=seed)
    obf = obfuscate_interleaved_cover(
        secret,
        n_copies=n_copies,
        mask_degree=3,
        mask_count=k_cnt,
        interleave_mode="unit_coupled",
        coupling_per_unit=coup,
        mask_refresh_interval=refresh,
        seed=seed + 900 + k_cnt * 10 + refresh,
    )
    verify_honest_slice_contract(secret, obf, seed=seed + 199)
    # Full 100%-coverage non-overlapping scan (`stride=win_len`, `max_windows=None`):
    # zero window-cap dilution even on 25,000-gate circuits.
    rc = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=win_len,
        stride=win_len,
        max_windows=None,
        mode="cone",
        max_k=24,
        seed=seed + 7000 + win_len,
    )
    return {
        "seed": seed,
        "label": label,
        "window_len": win_len,
        "parallel_copies": n_copies,
        "mask_count": k_cnt,
        "coupling_per_unit": coup,
        "mask_refresh_interval": refresh,
        "width": obf.circuit.n_wires,
        "gates": len(obf.circuit),
        "gate_overhead": round(len(obf.circuit) / len(secret), 2),
        "windows_scanned": rc.windows_scanned,
        "total_candidate_windows": rc.total_candidate_windows,
        "circuit_coverage_frac": rc.circuit_coverage_frac,
        "deeper_births": rc.deeper_births,
        "cone_recovered_births": rc.recovered_births,
        "cone_recovery_rate": round(rc.recovery_rate, 4),
        "cone_median_max_k": rc.median_max_cone_k,
        "cone_p90_k": rc.p90_k,
        "cone_exceeded_frac": round(
            rc.subsets_exceeded_budget / max(1, rc.subsets_within_budget + rc.subsets_exceeded_budget), 4
        ),
        "cone_sec": rc.elapsed_sec,
    }


def run_exp4d_full_coverage_stress(
    n_wires: int = 16,
    n_gates: int = 36,
    seeds: tuple[int, ...] = (101, 202, 303, 404, 505, 606),
    window_lens: tuple[int, ...] = (44, 96, 160),
    max_workers: int = 6,
) -> list[dict[str, Any]]:
    """Experiment 4D: Uncapped 100%-coverage, multi-window-length stress test (6 seeds).

    Eliminates both Confounder #1 (fixed `max_windows=60` / fixed `L=44` diluting scans on
    longer interleaved circuits) and Confounder #2 (small-sample 31-birth denominator) by
    scanning 100% of candidate windows (`max_windows=None`, `stride=L`) across `L in {44, 96, 160}`
    and 6 seeds (~65+ deeper births), reporting exact raw `x / N` birth counts.
    """
    from concurrent.futures import ProcessPoolExecutor

    configs = [
        # (label, n_copies, mask_count, coupling, refresh)
        ("unit_coupled_c2", 4, 1, 2, 0),
        ("coupled_c2_k1_r6", 4, 1, 2, 6),
        ("coupled_c2_k2_r0", 4, 2, 2, 0),
        ("coupled_c2_k2_r6", 4, 2, 2, 6),
    ]
    tasks = [
        (seed, label, n_wires, n_gates, n_copies, k_cnt, coup, refresh, win_len)
        for seed in seeds
        for (label, n_copies, k_cnt, coup, refresh) in configs
        for win_len in window_lens
    ]
    if max_workers <= 1:
        rows = [_eval_exp4d_task(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=max_workers) as ex:
            rows = list(ex.map(_eval_exp4d_task, tasks))
    return rows


def _eval_exp5_task(
    task: tuple[int, str, int, int, int, int, int, int, int, int],
) -> dict[str, Any]:
    """Worker for Experiment 5 (deterministic Cayley-expander mixing vs adaptive-L cone slicing)."""
    seed, label, n_wires, n_gates, n_copies, k_cnt, coup, refresh, win_len, stride = task
    secret = random_reversible_circuit(n_wires, n_gates, seed=seed)
    obf = obfuscate_interleaved_cover(
        secret,
        n_copies=n_copies,
        mask_degree=3,
        mask_count=k_cnt,
        interleave_mode="unit_expander",
        coupling_per_unit=coup,
        mask_refresh_interval=refresh,
        seed=seed + 900 + k_cnt * 10 + refresh,
    )
    verify_honest_slice_contract(secret, obf, seed=seed + 199)
    rc = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=win_len,
        stride=stride,
        max_windows=None,
        mode="cone",
        max_k=24,
        seed=seed + 7000 + win_len,
    )
    return {
        "seed": seed,
        "label": label,
        "window_len": win_len,
        "stride": stride,
        "parallel_copies": n_copies,
        "mask_count": k_cnt,
        "coupling_per_unit": coup,
        "mask_refresh_interval": refresh,
        "width": obf.circuit.n_wires,
        "gates": len(obf.circuit),
        "gate_overhead": round(len(obf.circuit) / len(secret), 2),
        "windows_scanned": rc.windows_scanned,
        "total_candidate_windows": rc.total_candidate_windows,
        "circuit_coverage_frac": rc.circuit_coverage_frac,
        "deeper_births": rc.deeper_births,
        "cone_recovered_births": rc.recovered_births,
        "cone_recovery_rate": round(rc.recovery_rate, 4),
        "cone_min_k": rc.min_k,
        "cone_median_k": rc.median_k,
        "cone_median_max_k": rc.median_max_cone_k,
        "cone_p90_k": rc.p90_k,
        "cone_exceeded_frac": round(
            rc.subsets_exceeded_budget / max(1, rc.subsets_within_budget + rc.subsets_exceeded_budget), 4
        ),
        "cone_sec": rc.elapsed_sec,
    }


def run_exp5_expander_defense(
    n_wires: int = 16,
    n_gates: int = 36,
    seeds: tuple[int, ...] = (101, 202, 303, 404, 505, 606),
    window_lens: tuple[int, ...] = (44, 96, 160),
    overlapping: bool = False,
    max_workers: int = 6,
) -> list[dict[str, Any]]:
    """Experiment 5: Deterministic Cayley-expander mixing vs uncapped adaptive-L cone slicing.

    Uses the exact same 6 secret circuits (`n=16, |C|=36`, `N=54` deeper births) and uncapped
    `max_windows=None` `L in {44, 96, 160}` scanner as Exp 4D to run a controlled ablation of
    deterministic expander coupling (`unit_expander`) against random coupling (`unit_coupled`).
    """
    from concurrent.futures import ProcessPoolExecutor

    configs = [
        # (label, n_copies, mask_count, expander_gates_per_unit, refresh)
        ("expander_e2_k1_r0", 4, 1, 2, 0),
        ("expander_e3_k1_r0", 4, 1, 3, 0),
        ("expander_e4_k1_r0", 4, 1, 4, 0),
        ("expander_e3_k1_r6", 4, 1, 3, 6),
    ]
    tasks = [
        (
            seed,
            label,
            n_wires,
            n_gates,
            n_copies,
            k_cnt,
            coup,
            refresh,
            win_len,
            max(1, win_len // 2) if overlapping else win_len,
        )
        for seed in seeds
        for (label, n_copies, k_cnt, coup, refresh) in configs
        for win_len in window_lens
    ]
    if max_workers <= 1:
        rows = [_eval_exp5_task(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=max_workers) as ex:
            rows = list(ex.map(_eval_exp5_task, tasks))
    return rows


def _eval_exp6_task(
    args: tuple[int, str, int, int, int, int, str, int | None],
) -> dict[str, Any]:
    """Top-level worker for Experiment 6 (strict deg>=4 births across Exp 4D/5B/6 defenses)."""
    seed, label, n_wires, n_gates, win_len, stride, attack_mode, excl_deg = args
    secret = random_reversible_circuit(n_wires=n_wires, n_gates=n_gates, seed=seed)
    if label == "unit_coupled_c2":
        obf = obfuscate_interleaved_cover(
            secret,
            n_copies=4,
            mask_degree=3,
            mask_count=1,
            interleave_mode="unit_coupled",
            coupling_per_unit=2,
            mask_refresh_interval=0,
            seed=seed + 710,
        )
    elif label == "coupled_c2_k2_r6":
        obf = obfuscate_interleaved_cover(
            secret,
            n_copies=4,
            mask_degree=3,
            mask_count=2,
            interleave_mode="unit_coupled",
            coupling_per_unit=2,
            mask_refresh_interval=6,
            seed=seed + 726,
        )
    elif label == "expander_e3_k1_r0":
        obf = obfuscate_interleaved_cover(
            secret,
            n_copies=4,
            mask_degree=3,
            mask_count=1,
            interleave_mode="unit_expander",
            coupling_per_unit=3,
            mask_refresh_interval=0,
            seed=seed + 910,
        )
    elif label == "shared_t2_e3_sr0":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=2,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=0,
            seed=seed + 1262,
        )
    elif label == "shared_t2_e3_sr1":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=2,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=1,
            seed=seed + 1269,
        )
    elif label == "shared_t2_e3_sr2":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=2,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=2,
            seed=seed + 1276,
        )
    elif label == "shared_t2_e3_sr2_disjoint":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=2,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=2,
            avoid_active_shares=True,
            seed=seed + 1276,
        )
    elif label == "shared_t3_e3_sr2":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=3,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=2,
            seed=seed + 1277,
        )
    elif label == "shared_t3_e3_sr2_disjoint":
        obf = obfuscate_shared_expander(
            secret,
            n_copies=4,
            n_shares=3,
            mask_degree=3,
            mask_count=1,
            expander_per_unit=3,
            share_refresh_per_unit=2,
            avoid_active_shares=True,
            seed=seed + 1277,
        )
    else:
        raise ValueError(f"unknown exp6 label: {label}")

    verify_honest_slice_contract(secret, obf, seed=seed + 299)
    rc = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=win_len,
        stride=stride,
        max_windows=None,
        mode=attack_mode,  # type: ignore[arg-type]
        max_k=24,
        exclude_input_degree=excl_deg,
        seed=seed + 8000 + win_len,
    )
    return {
        "seed": seed,
        "label": label,
        "attack_mode": attack_mode,
        "exclude_input_degree": excl_deg if excl_deg is not None else 2,
        "window_len": win_len,
        "stride": stride,
        "width": obf.circuit.n_wires,
        "gates": len(obf.circuit),
        "gate_overhead": round(len(obf.circuit) / len(secret), 2),
        "windows_scanned": rc.windows_scanned,
        "total_candidate_windows": rc.total_candidate_windows,
        "circuit_coverage_frac": rc.circuit_coverage_frac,
        "deeper_births": rc.deeper_births,
        "cone_recovered_births": rc.recovered_births,
        "cone_recovery_rate": round(rc.recovery_rate, 4),
        "cone_min_k": rc.min_k,
        "cone_median_k": rc.median_k,
        "cone_median_max_k": rc.median_max_cone_k,
        "cone_p90_k": rc.p90_k,
        "cone_exceeded_frac": round(
            rc.subsets_exceeded_budget / max(1, rc.subsets_within_budget + rc.subsets_exceeded_budget), 4
        ),
        "cone_sec": rc.elapsed_sec,
    }


def run_exp6_shared_carrier_defense(
    n_wires: int = 16,
    n_gates: int = 36,
    seeds: tuple[int, ...] = (101, 202, 303, 404, 505, 606),
    labels: tuple[str, ...] = (
        "unit_coupled_c2",
        "coupled_c2_k2_r6",
        "expander_e3_k1_r0",
        "shared_t2_e3_sr0",
        "shared_t2_e3_sr1",
        "shared_t2_e3_sr2",
    ),
    window_lens: tuple[int, ...] = (44, 96, 160),
    attack_mode: str = "cone",
    overlapping: bool = True,
    exclude_input_degree: int | None = 3,
    max_workers: int = 6,
) -> list[dict[str, Any]]:
    """Experiment 6: Additive t-share carrier diffusion vs overlapping cone & pair-cone slicing.

    Evaluates strictly `degree >= 4` births (`exclude_input_degree=3`, eliminating pre-fire raw-input
    degree-3 artifacts) across all 6 secret circuits (`N = 33` births) under uncapped overlapping
    `stride = L/2` scanning.
    """
    from concurrent.futures import ProcessPoolExecutor

    tasks = [
        (
            seed,
            label,
            n_wires,
            n_gates,
            win_len,
            max(1, win_len // 2) if overlapping else win_len,
            attack_mode,
            exclude_input_degree,
        )
        for label in labels
        for win_len in window_lens
        for seed in seeds
    ]
    if max_workers <= 1:
        rows = [_eval_exp6_task(t) for t in tasks]
    else:
        with ProcessPoolExecutor(max_workers=max_workers) as ex:
            rows = list(ex.map(_eval_exp6_task, tasks))
    return rows


def run_all_benchmarks(out_dir: Path, include_exp4: bool = True) -> dict[str, Any]:
    """Run the benchmark suite and persist JSON + CSV artifacts in `out_dir`.

    When `include_exp4=False` (`--fast`), runs Experiments 1-3 (~50s on Apple Silicon).
    When `include_exp4=True` (default), runs all Experiments 1-4C (~9-10 min on Apple Silicon).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()
    total_stages = 6 if include_exp4 else 3

    print(f"[1/{total_stages}] Running Experiment 1: Algebraic Exposure Phase Transition & Resynthesis...")
    exp1 = run_exp1_exposure_phase_transition()
    print(f"      done ({len(exp1)} runs)")

    print(f"[2/{total_stages}] Running Experiment 2: Tensor-Power GF(2) Elimination Width Scaling...")
    exp2 = run_exp2_tensor_power_scaling()
    print(f"      done ({len(exp2['measurements'])} width/degree points)")

    print(f"[3/{total_stages}] Running Experiment 3: CDCL SAT (CaDiCaL195) Preimage Inversion Scaling...")
    exp3 = run_exp3_sat_preimage_scaling()
    print(f"      done ({len(exp3)} SAT instances)")

    payload: dict[str, Any] = {
        "exp1_exposure": exp1,
        "exp2_tensor_scaling": exp2,
        "exp3_sat_scaling": exp3,
    }
    csv_tables: list[tuple[str, list[dict[str, Any]]]] = [
        ("exp1_exposure.csv", exp1),
        ("exp2_tensor_scaling.csv", exp2["measurements"]),
        ("exp3_sat_scaling.csv", exp3),
    ]

    if include_exp4:
        print(f"[4/{total_stages}] Running Experiment 4A-B: Active-Wire Local-Window & Coupling Frontier...")
        exp4 = run_exp4_local_window_scaling()
        print(
            f"      done ({len(exp4['width_illusion'])} width points, "
            f"{len(exp4['coupling_frontier'])} coupling points)"
        )

        print(f"[5/{total_stages}] Running Experiment 4C: Dynamic Mask Rotation vs K=2 Multi-Mask...")
        exp4c = run_exp4c_tail_closing()
        exp4["tail_closing"] = exp4c
        print(f"      done ({len(exp4c)} tail-closing points)")

        print(f"[6/{total_stages}] Running Experiment 4D: Uncapped 100%-Coverage Adaptive-Window Stress Test...")
        exp4d = run_exp4d_full_coverage_stress()
        exp4["full_coverage_stress"] = exp4d
        print(f"      done ({len(exp4d)} full-coverage points)")

        payload["exp4_local_window"] = exp4
        csv_tables.extend(
            [
                ("exp4a_width_illusion.csv", exp4["width_illusion"]),
                ("exp4b_coupling_frontier.csv", exp4["coupling_frontier"]),
                ("exp4c_tail_closing.csv", exp4c),
                ("exp4d_full_coverage.csv", exp4d),
            ]
        )

    payload["total_wall_sec"] = round(time.perf_counter() - t_start, 2)

    (out_dir / "benchmarks.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    for name, table in csv_tables:
        if table:
            with (out_dir / name).open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(table[0].keys()))
                writer.writeheader()
                writer.writerows(table)

    return payload
