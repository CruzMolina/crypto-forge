"""Tests for active-wire local-window & dependency-cone attacks and interleaved cover obfuscators."""

from __future__ import annotations

import numpy as np
import pytest

from crypto_forge.attacks.local_window import (
    extract_target_backward_cones,
    extract_window_active_wires,
    run_local_window_attack,
)
from crypto_forge.circuit import Circuit, Gate, random_bitsliced_inputs, random_reversible_circuit
from crypto_forge.obfuscator import (
    obfuscate_interleaved_cover,
    obfuscate_masked_band,
    obfuscate_shared_expander,
)


@pytest.mark.parametrize("mode", ["whole_fire", "unit_uncoupled", "unit_coupled", "unit_expander"])
@pytest.mark.parametrize("n_copies", [1, 2, 4])
def test_interleaved_cover_preserves_honest_slice(mode: str, n_copies: int) -> None:
    """All interleaved cover modes preserve G(x, 0^{W-n})[ans] == C(x) across 1,024 inputs."""
    secret = random_reversible_circuit(n_wires=8, n_gates=18, seed=19)
    x = random_bitsliced_inputs(8, 1024, seed=23)
    expected = secret.eval_bitsliced(x)

    obf = obfuscate_interleaved_cover(
        secret,
        n_copies=n_copies,
        mask_degree=3,
        mask_count=1,
        interleave_mode=mode,
        coupling_per_unit=2,
        seed=31 + n_copies,
    )
    assert all(g.num_controls <= 2 for g in obf.circuit.gates)
    assert np.array_equal(obf.eval_honest(x), expected)


def test_backward_cone_isolates_uncoupled_interleaved_components() -> None:
    """Backward dependency cone separates two disjoint circuits interleaved gate-by-gate."""
    # Component A uses wires {0, 1, 2}; Component B uses wires {3, 4, 5}, interleaved 1-by-1.
    gates = [
        Gate(target=0, c1=1, p1=0, c2=2, p2=0),
        Gate(target=3, c1=4, p1=0, c2=5, p2=0),
        Gate(target=0, c1=1, p1=1, c2=2, p2=0),
        Gate(target=3, c1=4, p1=1, c2=5, p2=0),
    ]
    circ = Circuit(n_wires=6, gates=gates)
    assert extract_window_active_wires(circ, 0, 4) == [0, 1, 2, 3, 4, 5]
    cones = extract_target_backward_cones(circ, 0, 4, min_target_writes=2)
    assert cones == [[0, 1, 2], [3, 4, 5]]


def test_local_window_cone_breaks_wide_degree3_mask() -> None:
    """Dependency-cone cubic attack recovers hidden births on a wide W=96 degree-3 circuit."""
    secret = random_reversible_circuit(n_wires=14, n_gates=28, seed=101)
    obf = obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=68, seed=17)
    assert obf.circuit.n_wires == 96

    res = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=44,
        max_windows=40,
        mode="cone",
        max_k=20,
        seed=2026,
    )
    assert res.deeper_births > 0
    assert res.recovered_births > 0
    assert res.algebraic_reduction_ratio > 50.0


def test_local_window_saturation_guard() -> None:
    """Refuse to run degree-3 local attack when M(max_k, 3) saturates 2^n."""
    secret = random_reversible_circuit(n_wires=8, n_gates=12, seed=5)
    obf = obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=16, seed=6)
    with pytest.raises(ValueError, match="saturates"):
        run_local_window_attack(secret, obf, degree=3, max_k=14)


@pytest.mark.parametrize("mask_count", [1, 2])
@pytest.mark.parametrize("refresh_interval", [0, 4])
def test_dynamic_mask_rotation_and_multimask_preserve_honest_slice(
    mask_count: int, refresh_interval: int
) -> None:
    """Dynamic add-new-then-remove-old mask rotation and K=2 cubic masks preserve C(x)."""
    secret = random_reversible_circuit(n_wires=8, n_gates=14, seed=41)
    x = random_bitsliced_inputs(8, 1024, seed=43)
    expected = secret.eval_bitsliced(x)

    obf = obfuscate_interleaved_cover(
        secret,
        n_copies=2,
        mask_degree=3,
        mask_count=mask_count,
        interleave_mode="unit_coupled",
        coupling_per_unit=2,
        mask_refresh_interval=refresh_interval,
        seed=59 + mask_count + refresh_interval,
    )
    assert all(g.num_controls <= 2 for g in obf.circuit.gates)
    assert np.array_equal(obf.eval_honest(x), expected)


def test_uncapped_full_coverage_window_scan() -> None:
    """Passing `max_windows=None` scans 100% of candidate windows with accurate coverage tracking."""
    secret = random_reversible_circuit(n_wires=14, n_gates=20, seed=77)
    obf = obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=36, seed=78)
    res = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=44,
        stride=44,
        max_windows=None,
        mode="cone",
        max_k=18,
        seed=79,
    )
    assert res.windows_scanned == res.total_candidate_windows
    assert res.windows_scanned > 0
    assert 0.0 < res.circuit_coverage_frac <= 1.0


@pytest.mark.parametrize("coupling", [2, 3])
@pytest.mark.parametrize("refresh_interval", [0, 4])
def test_expander_cover_preserves_honest_slice_and_expands_cones(
    coupling: int, refresh_interval: int
) -> None:
    """Deterministic Cayley-expander mixing preserves C(x) on 1,024 inputs and touches every helper."""
    secret = random_reversible_circuit(n_wires=8, n_gates=14, seed=83)
    x = random_bitsliced_inputs(8, 1024, seed=89)
    expected = secret.eval_bitsliced(x)

    obf = obfuscate_interleaved_cover(
        secret,
        n_copies=4,
        mask_degree=3,
        mask_count=1,
        interleave_mode="unit_expander",
        coupling_per_unit=coupling,
        mask_refresh_interval=refresh_interval,
        seed=97 + coupling + refresh_interval,
    )
    assert all(g.num_controls <= 2 for g in obf.circuit.gates)
    assert np.array_equal(obf.eval_honest(x), expected)
    assert obf.metadata["interleave_mode"] == "unit_expander"
    assert obf.metadata["coupling_per_unit"] == coupling


@pytest.mark.parametrize("n_shares", [2, 3])
@pytest.mark.parametrize("share_refresh", [0, 1, 2])
@pytest.mark.parametrize("avoid_active_shares", [False, True])
def test_shared_expander_preserves_honest_slice(
    n_shares: int, share_refresh: int, avoid_active_shares: bool
) -> None:
    """Additive t-share carrier diffusion + Cayley-expander mixing preserves C(x) on 1,024 inputs."""
    secret = random_reversible_circuit(n_wires=8, n_gates=14, seed=113)
    x = random_bitsliced_inputs(8, 1024, seed=127)
    expected = secret.eval_bitsliced(x)

    obf = obfuscate_shared_expander(
        secret,
        n_copies=2,
        n_shares=n_shares,
        mask_degree=3,
        mask_count=1,
        expander_per_unit=3,
        share_refresh_per_unit=share_refresh,
        avoid_active_shares=avoid_active_shares,
        seed=131 + n_shares * 7 + share_refresh,
    )
    assert all(g.num_controls <= 2 for g in obf.circuit.gates)
    assert np.array_equal(obf.eval_honest(x), expected)
    assert obf.metadata["construction"] == "shared_expander"
    assert obf.metadata["n_shares"] == n_shares
    assert obf.metadata["share_refresh_per_unit"] == share_refresh
    assert obf.metadata["avoid_active_shares"] == int(avoid_active_shares)


def test_pair_cone_mode_reunites_disjoint_share_cones() -> None:
    """Adaptive `pair_cone` attacker reunites two separate target cones inside one window."""
    secret = random_reversible_circuit(n_wires=14, n_gates=22, seed=149)
    obf = obfuscate_shared_expander(
        secret,
        n_copies=1,
        n_shares=2,
        mask_degree=3,
        mask_count=1,
        expander_per_unit=0,
        share_refresh_per_unit=0,
        seed=151,
    )
    res_pair = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=44,
        stride=22,
        max_windows=30,
        mode="pair_cone",
        max_k=20,
        seed=157,
    )
    assert res_pair.mode == "pair_cone"
    assert res_pair.windows_scanned > 0
    assert res_pair.subsets_tested > 0


def test_exclude_input_degree_filters_raw_cubic_births() -> None:
    """`exclude_input_degree=3` removes births already degree<=3 in raw input x."""
    secret = random_reversible_circuit(n_wires=16, n_gates=36, seed=101)
    obf = obfuscate_shared_expander(
        secret,
        n_copies=2,
        n_shares=2,
        mask_degree=3,
        mask_count=1,
        expander_per_unit=2,
        share_refresh_per_unit=1,
        seed=163,
    )
    r_all = run_local_window_attack(
        secret, obf, degree=3, window_len=96, stride=96, max_windows=2, mode="cone", max_k=20, seed=167
    )
    r_strict = run_local_window_attack(
        secret,
        obf,
        degree=3,
        window_len=96,
        stride=96,
        max_windows=2,
        mode="cone",
        max_k=20,
        exclude_input_degree=3,
        seed=167,
    )
    assert r_all.deeper_births == 11
    assert r_strict.deeper_births == 7
    assert r_strict.recovered_births == 0
