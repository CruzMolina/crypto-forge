"""Attack 4: Industrial CDCL SAT Preimage Inversion Attack (PySAT / CaDiCaL195).

Given a published obfuscated circuit G on W wires satisfying:
    G(x, 0^{W - n})[answer_slice] == C(x)
and a target output y = C(x*), encodes G as a Tseitin CNF formula with:
  - input wires 0..n-1 free (the unknown preimage x)
  - auxiliary input wires n..W-1 pinned to 0 (the honest slice)
  - output wires in `answer_slice` pinned to y
  - all other output wires (junk) left unconstrained!

Measures exact wall-clock solve time, CDCL conflicts, decisions, and propagations
under a strict conflict budget, comparing raw C against width-expanded / masked / parallel-cover G.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Sequence

from pysat.solvers import Solver

from crypto_forge.circuit import Gate
from crypto_forge.obfuscator import ObfuscatedCircuit


def _add_xor2(clauses: list[list[int]], out: int, a: int, b: int) -> None:
    """Encode `out <-> (a XOR b)` in 4 CNF clauses."""
    clauses.append([-out, a, b])
    clauses.append([-out, -a, -b])
    clauses.append([out, -a, b])
    clauses.append([out, a, -b])


def _add_and2(clauses: list[list[int]], out: int, a: int, b: int) -> None:
    """Encode `out <-> (a AND b)` in 3 CNF clauses."""
    clauses.append([-out, a])
    clauses.append([-out, b])
    clauses.append([out, -a, -b])


def encode_honest_slice_cnf(
    obf: ObfuscatedCircuit, target_bits: Sequence[int]
) -> tuple[list[list[int]], list[int], int]:
    """Tseitin-encode `G(x, 0^{W - n})[answer_slice] == target_bits`.

    Returns `(clauses, input_vars, total_vars)`.
    """
    n = obf.n_logical
    w = obf.circuit.n_wires
    if len(target_bits) != n:
        raise ValueError(f"expected {n} target bits, got {len(target_bits)}")

    clauses: list[list[int]] = []
    # Variable IDs are 1-indexed.
    next_var = w + 1
    current = list(range(1, w + 1))
    input_vars = list(current[:n])

    # Pin auxiliary input wires n..W-1 to 0 (false).
    for aux_var in current[n:]:
        clauses.append([-aux_var])

    for g in obf.circuit.gates:
        t_old = current[g.target]
        if g.c1 < 0:
            # NOT gate: just negate the literal representing wire t (zero extra clauses!).
            current[g.target] = -t_old
        elif g.c2 < 0:
            # CNOT gate: t_new <-> t_old XOR (c1 ^ p1)
            c1_lit = -current[g.c1] if g.p1 else current[g.c1]
            t_new = next_var
            next_var += 1
            _add_xor2(clauses, t_new, t_old, c1_lit)
            current[g.target] = t_new
        else:
            # CCNOT gate: prod <-> (c1 ^ p1) AND (c2 ^ p2); t_new <-> t_old XOR prod
            c1_lit = -current[g.c1] if g.p1 else current[g.c1]
            c2_lit = -current[g.c2] if g.p2 else current[g.c2]
            prod = next_var
            t_new = next_var + 1
            next_var += 2
            _add_and2(clauses, prod, c1_lit, c2_lit)
            _add_xor2(clauses, t_new, t_old, prod)
            current[g.target] = t_new

    # Pin answer_slice output literals to target_bits.
    ans_lits = current[obf.answer_slice]
    for lit, bit in zip(ans_lits, target_bits):
        clauses.append([lit if bit else -lit])

    return clauses, input_vars, next_var - 1


@dataclass(slots=True)
class SatResult:
    """Result of one CDCL SAT preimage attack."""

    status: str  # "SAT", "UNSAT", or "BUDGET_EXCEEDED"
    recovered_matches_target: bool
    n_vars: int
    n_clauses: int
    conflicts: int
    decisions: int
    propagations: int
    solve_sec: float


def run_sat_preimage_attack(
    obf: ObfuscatedCircuit,
    target_bits: Sequence[int],
    conflict_budget: int = 200_000,
    solver_name: str = "cadical195",
) -> SatResult:
    """Run PySAT CDCL solver to find a preimage x with `G(x, 0^{W-n})[ans] == target_bits`."""
    clauses, input_vars, n_vars = encode_honest_slice_cnf(obf, target_bits)
    t0 = time.perf_counter()
    with Solver(name=solver_name, bootstrap_with=clauses) as solver:
        solver.conf_budget(conflict_budget)
        res = solver.solve_limited(expect_interrupt=True)
        solve_sec = time.perf_counter() - t0
        stats = solver.accum_stats()
        conflicts = int(stats.get("conflicts", 0))
        decisions = int(stats.get("decisions", 0))
        propagations = int(stats.get("propagations", 0))

        if res is True:
            model = set(solver.get_model() or [])
            x_rec = [1 if v in model else 0 for v in input_vars]
            full_in = x_rec + [0] * (obf.circuit.n_wires - obf.n_logical)
            out = obf.circuit.eval_scalar(full_in)[obf.answer_slice]
            ok = out == list(target_bits)
            return SatResult(
                status="SAT",
                recovered_matches_target=ok,
                n_vars=n_vars,
                n_clauses=len(clauses),
                conflicts=conflicts,
                decisions=decisions,
                propagations=propagations,
                solve_sec=solve_sec,
            )
        elif res is False:
            return SatResult(
                status="UNSAT",
                recovered_matches_target=False,
                n_vars=n_vars,
                n_clauses=len(clauses),
                conflicts=conflicts,
                decisions=decisions,
                propagations=propagations,
                solve_sec=solve_sec,
            )
        else:
            return SatResult(
                status="BUDGET_EXCEEDED",
                recovered_matches_target=False,
                n_vars=n_vars,
                n_clauses=len(clauses),
                conflicts=conflicts,
                decisions=decisions,
                propagations=propagations,
                solve_sec=solve_sec,
            )
