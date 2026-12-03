"""Automated cryptanalytic attack suite for reversible-circuit obfuscation."""

from crypto_forge.attacks.census import CensusResult, run_affine_census
from crypto_forge.attacks.local_window import LocalWindowResult, run_local_window_attack
from crypto_forge.attacks.quadratic import QuadraticResult, run_quadratic_attack, time_tensor_elim
from crypto_forge.attacks.resynthesis import ResynthesisResult, run_resynthesis_attack
from crypto_forge.attacks.sat import SatResult, run_sat_preimage_attack

__all__ = [
    "CensusResult",
    "LocalWindowResult",
    "QuadraticResult",
    "ResynthesisResult",
    "SatResult",
    "run_affine_census",
    "run_local_window_attack",
    "run_quadratic_attack",
    "run_resynthesis_attack",
    "run_sat_preimage_attack",
    "time_tensor_elim",
]
