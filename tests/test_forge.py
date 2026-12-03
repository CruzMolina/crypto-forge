"""Correctness and soundness tests for Crypto Forge circuits, obfuscators, and attacks."""

from __future__ import annotations

import numpy as np
import pytest

from crypto_forge.attacks.census import run_affine_census
from crypto_forge.attacks.quadratic import run_quadratic_attack, time_tensor_elim
from crypto_forge.attacks.resynthesis import (
    run_resynthesis_attack,
    simplify_commuting_cancellations,
)
from crypto_forge.attacks.sat import run_sat_preimage_attack
from crypto_forge.circuit import (
    Circuit,
    emit_mct_dirty,
    random_bitsliced_inputs,
    random_reversible_circuit,
)
from crypto_forge.obfuscator import (
    ObfuscatedCircuit,
    obfuscate_local_mix,
    obfuscate_masked_band,
    obfuscate_parallel_cover,
)


@pytest.mark.parametrize("n_controls", [0, 1, 2, 3, 4, 5, 6])
def test_emit_mct_dirty_exact_and_restores_helpers(n_controls: int) -> None:
    """Barenco Lemma 7.2 dirty-helper ladder computes exact conjunction and restores every helper."""
    n_helpers = max(0, n_controls - 2)
    n_wires = 1 + n_controls + n_helpers
    target = 0
    rng = np.random.default_rng(100 + n_controls)
    controls = [(1 + i, int(rng.integers(0, 2))) for i in range(n_controls)]
    helpers = [1 + n_controls + j for j in range(n_helpers)]

    gates = emit_mct_dirty(target, controls, helpers)
    circ = Circuit(n_wires=n_wires, gates=gates)

    # Verify every gate has at most 2 controls.
    assert all(g.num_controls <= 2 for g in gates)

    # Test on 256 random dirty states.
    inputs = random_bitsliced_inputs(n_wires, 256, seed=999 + n_controls)
    outputs = circ.eval_bitsliced(inputs)

    # Every control wire and every dirty helper wire must be restored bit-for-bit!
    for w in range(1, n_wires):
        assert np.array_equal(outputs[w], inputs[w]), f"wire {w} was not restored!"

    # Target wire must equal target ^ prod_{(w, p)} (x_w ^ p).
    all_ones = np.uint64(0xFFFFFFFFFFFFFFFF)
    prod = np.full(inputs.shape[1], all_ones, dtype=np.uint64)
    for w, p in controls:
        lit = inputs[w] ^ all_ones if p else inputs[w]
        prod &= lit
    expected_target = inputs[target] ^ prod
    assert np.array_equal(outputs[target], expected_target)


def test_all_obfuscators_preserve_honest_slice_contract() -> None:
    """Every obfuscator matches C(x) on the honest slice across 1,024 random inputs."""
    secret = random_reversible_circuit(n_wires=8, n_gates=25, seed=7)
    x = random_bitsliced_inputs(8, 1024, seed=13)
    expected = secret.eval_bitsliced(x)

    obfs = [
        obfuscate_local_mix(secret, seed=1),
        obfuscate_masked_band(secret, mask_degree=1, mask_count=1, seed=2),
        obfuscate_masked_band(secret, mask_degree=2, mask_count=1, seed=3),
        obfuscate_masked_band(secret, mask_degree=2, mask_count=2, seed=4),
        obfuscate_masked_band(secret, mask_degree=3, mask_count=1, seed=5),
        obfuscate_parallel_cover(secret, n_copies=2, mask_degree=2, mask_count=1, seed=6),
        obfuscate_parallel_cover(secret, n_copies=3, mask_degree=3, mask_count=1, seed=7),
    ]

    for obf in obfs:
        assert all(g.num_controls <= 2 for g in obf.circuit.gates)
        actual = obf.eval_honest(x)
        assert np.array_equal(actual, expected), f"{obf.name} broke honest-slice equivalence"


def test_exposure_phase_transition_algebraic() -> None:
    """Verify the expected algebraic exposure phase transition across mask degrees 1, 2, 3."""
    # Use n=12 (2^12 = 4096) so the degree-2 feature space (<= 1036 monomials) never saturates 2^n.
    secret = random_reversible_circuit(n_wires=12, n_gates=36, seed=42)

    obf_d1 = obfuscate_masked_band(secret, mask_degree=1, mask_count=1, band_wires=20, seed=1)
    obf_d2 = obfuscate_masked_band(secret, mask_degree=2, mask_count=1, band_wires=20, seed=2)
    obf_d3 = obfuscate_masked_band(secret, mask_degree=3, mask_count=1, band_wires=22, seed=3)

    c1 = run_affine_census(secret, obf_d1, n_cuts=20, seed=10)
    c2 = run_affine_census(secret, obf_d2, n_cuts=20, seed=10)
    c3 = run_affine_census(secret, obf_d3, n_cuts=20, seed=10)

    # Degree-1 masking hides wires directly, but GF(2) affine span recovers them!
    assert c1.direct_exposed == 0
    assert c1.affine_exposed > 0

    # Degree-2 and Degree-3 masking defeat BOTH direct and Degree-1 affine census completely!
    assert c2.direct_exposed == 0
    assert c2.affine_exposed == 0
    assert c3.direct_exposed == 0
    assert c3.affine_exposed == 0

    # Degree-2 tensor-power attack recovers hidden births on mask_d2, but gets 0 on mask_d3!
    q2 = run_quadratic_attack(secret, obf_d2, n_cuts=6, seed=20)
    q3 = run_quadratic_attack(secret, obf_d3, n_cuts=6, seed=20)
    assert q2.quadratic_exposed > 0
    assert q3.quadratic_exposed == 0


def test_resynthesis_preserves_function_and_compresses_local_mix() -> None:
    """Commutation cancellation preserves functionality and shrinks naive local_mix."""
    secret = random_reversible_circuit(n_wires=8, n_gates=20, seed=55)
    obf = obfuscate_local_mix(secret, mix_pairs=30, shuffle_swaps=100, seed=56)

    simp = simplify_commuting_cancellations(obf.circuit, window=64)
    x = random_bitsliced_inputs(8, 512, seed=57)
    assert np.array_equal(simp.eval_bitsliced(x), secret.eval_bitsliced(x))
    assert len(simp) < len(obf.circuit)

    res = run_resynthesis_attack(secret, obf, window=64, seed=58)
    assert res.compression_ratio < 0.8


def test_sat_preimage_recovers_valid_input() -> None:
    """CDCL SAT preimage attack finds a valid preimage on raw and masked circuits."""
    secret = random_reversible_circuit(n_wires=6, n_gates=14, seed=77)
    x_star = [1, 0, 1, 1, 0, 1]
    target = secret.eval_scalar(x_star)

    for obf in [
        ObfuscatedCircuit("raw", secret, 6, slice(0, 6), {}),
        obfuscate_masked_band(secret, mask_degree=2, mask_count=1, band_wires=14, seed=78),
    ]:
        res = run_sat_preimage_attack(obf, target, conflict_budget=50_000)
        assert res.status == "SAT"
        assert res.recovered_matches_target


def test_tensor_elim_rank() -> None:
    """Packed GF(2) tensor elimination achieves full rank on random states."""
    r = time_tensor_elim(width=12, degree=2, seed=1)
    assert r["monomials"] == 1 + 12 + 66
    assert r["rank"] == r["monomials"]
