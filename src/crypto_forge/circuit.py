"""Reversible Boolean circuits with bit-sliced uint64 evaluation.

Every gate has at most two controls and is self-inverse:
  - NOT(t):                  t ^= 1
  - CNOT(t, c1, p1):         t ^= (c1 ^ p1)
  - CCNOT(t, c1, p1, c2, p2): t ^= (c1 ^ p1) & (c2 ^ p2)

The g57 gate (`t ^= b | ~c = 1 ^ (~b & c)`) used by Local Mixing is represented
as a polarized CCNOT followed by a NOT, or evaluated directly via its two-gate
or single-gate equivalence. All gates satisfy `target not in controls`, so every
gate is an involution and `circuit.inverse()` is exact gate reversal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

ALL_ONES = np.uint64(0xFFFFFFFFFFFFFFFF)
ZERO = np.uint64(0)


@dataclass(frozen=True, slots=True)
class Gate:
    """A reversible Boolean gate with 0, 1, or 2 polarized controls.

    Controls are pairs `(wire_index, invert_flag)` where `invert_flag=1` means
    the negated wire `~x_wire` enters the conjunction.
    """

    target: int
    c1: int = -1
    p1: int = 0
    c2: int = -1
    p2: int = 0

    def __post_init__(self) -> None:
        if self.target < 0:
            raise ValueError(f"negative target wire: {self.target}")
        if self.c1 == self.target or self.c2 == self.target:
            raise ValueError(f"target wire {self.target} appears in controls ({self.c1}, {self.c2})")
        if self.c1 >= 0 and self.c1 == self.c2:
            raise ValueError(f"duplicate control wire: {self.c1}")

    @property
    def num_controls(self) -> int:
        return (1 if self.c1 >= 0 else 0) + (1 if self.c2 >= 0 else 0)

    @property
    def controls(self) -> tuple[int, ...]:
        if self.c1 < 0:
            return ()
        if self.c2 < 0:
            return (self.c1,)
        return (self.c1, self.c2)

    @property
    def wires(self) -> tuple[int, ...]:
        return (self.target,) + self.controls

    def commutes_with(self, other: Gate) -> bool:
        """Sufficient syntactic commutation check: neither gate writes a control of the other."""
        if self.target == other.target:
            return True
        if self.target in other.controls or other.target in self.controls:
            return False
        return True

    def remap(self, wire_map: Sequence[int]) -> Gate:
        """Relabel all wires through `wire_map`."""
        return Gate(
            target=wire_map[self.target],
            c1=wire_map[self.c1] if self.c1 >= 0 else -1,
            p1=self.p1,
            c2=wire_map[self.c2] if self.c2 >= 0 else -1,
            p2=self.p2,
        )

    def apply_inplace(self, state: np.ndarray) -> None:
        """Apply this gate in-place to a bit-sliced state of shape `(n_wires, n_words)` uint64."""
        if self.c1 < 0:
            state[self.target] ^= ALL_ONES
            return
        v1 = state[self.c1] ^ ALL_ONES if self.p1 else state[self.c1]
        if self.c2 < 0:
            state[self.target] ^= v1
            return
        v2 = state[self.c2] ^ ALL_ONES if self.p2 else state[self.c2]
        state[self.target] ^= v1 & v2

    def apply_scalar(self, bits: list[int]) -> None:
        """Apply this gate in-place to a list of 0/1 ints."""
        if self.c1 < 0:
            bits[self.target] ^= 1
            return
        v1 = bits[self.c1] ^ self.p1
        if self.c2 < 0:
            bits[self.target] ^= v1
            return
        v2 = bits[self.c2] ^ self.p2
        bits[self.target] ^= v1 & v2


@dataclass(slots=True)
class Circuit:
    """A reversible circuit on `n_wires` wires."""

    n_wires: int
    gates: list[Gate]

    def __len__(self) -> int:
        return len(self.gates)

    def inverse(self) -> Circuit:
        """Exact inverse circuit (every gate is an involution)."""
        return Circuit(self.n_wires, list(reversed(self.gates)))

    def eval_bitsliced(self, inputs: np.ndarray) -> np.ndarray:
        """Evaluate circuit on bit-sliced inputs of shape `(n_wires, n_words)` uint64."""
        if inputs.shape[0] != self.n_wires:
            raise ValueError(f"expected {self.n_wires} wires, got {inputs.shape[0]}")
        state = inputs.copy()
        for gate in self.gates:
            gate.apply_inplace(state)
        return state

    def eval_scalar(self, bits: Sequence[int]) -> list[int]:
        """Evaluate circuit on a single bit vector of length `n_wires`."""
        if len(bits) != self.n_wires:
            raise ValueError(f"expected {self.n_wires} bits, got {len(bits)}")
        state = list(bits)
        for gate in self.gates:
            gate.apply_scalar(state)
        return state

    def eval_honest_slice(
        self, x_bitsliced: np.ndarray, answer_slice: slice
    ) -> np.ndarray:
        """Evaluate on `(x, 0^{W - n})` and project `answer_slice`."""
        n_in, n_words = x_bitsliced.shape
        state = np.zeros((self.n_wires, n_words), dtype=np.uint64)
        state[:n_in] = x_bitsliced
        for gate in self.gates:
            gate.apply_inplace(state)
        return state[answer_slice]

    def internal_births(self, x_bitsliced: np.ndarray) -> tuple[np.ndarray, list[int]]:
        """Record internal birth bit-vectors (excluding each wire's final output value).

        Returns `(births, gate_indices)` where `births` has shape `(n_births, n_words)` uint64.
        """
        state = x_bitsliced.copy()
        last_write: dict[int, int] = {}
        for idx, g in enumerate(self.gates):
            last_write[g.target] = idx

        births: list[np.ndarray] = []
        indices: list[int] = []
        for idx, g in enumerate(self.gates):
            g.apply_inplace(state)
            if last_write[g.target] != idx:
                births.append(state[g.target].copy())
                indices.append(idx)
        if not births:
            return np.zeros((0, x_bitsliced.shape[1]), dtype=np.uint64), []
        return np.stack(births, axis=0), indices

    def trace_cuts(
        self, x_bitsliced: np.ndarray, cut_positions: Iterable[int]
    ) -> list[tuple[int, np.ndarray]]:
        """Capture full `n_wires`-wire state snapshots at requested cut positions (0..len(gates))."""
        wanted = sorted(set(cut_positions))
        n_in, n_words = x_bitsliced.shape
        state = np.zeros((self.n_wires, n_words), dtype=np.uint64)
        state[:n_in] = x_bitsliced

        snapshots: list[tuple[int, np.ndarray]] = []
        ptr = 0
        while ptr < len(wanted) and wanted[ptr] == 0:
            snapshots.append((0, state.copy()))
            ptr += 1

        for idx, gate in enumerate(self.gates, start=1):
            gate.apply_inplace(state)
            while ptr < len(wanted) and wanted[ptr] == idx:
                snapshots.append((idx, state.copy()))
                ptr += 1
        return snapshots


def random_bitsliced_inputs(n_wires: int, n_samples: int, seed: int) -> np.ndarray:
    """Sample `n_samples` (rounded up to multiple of 64) uniform random inputs as uint64."""
    n_words = (n_samples + 63) // 64
    rng = np.random.default_rng(seed)
    return rng.integers(0, 1 << 64, size=(n_wires, n_words), dtype=np.uint64)


def random_reversible_circuit(
    n_wires: int,
    n_gates: int,
    seed: int,
    polarize: bool = True,
) -> Circuit:
    """Generate a random reversible 2-control Toffoli circuit on `n_wires` wires."""
    if n_wires < 3:
        raise ValueError("need at least 3 wires for 2-control Toffoli gates")
    rng = np.random.default_rng(seed)
    gates: list[Gate] = []
    for _ in range(n_gates):
        wires = rng.choice(n_wires, size=3, replace=False)
        t, c1, c2 = int(wires[0]), int(wires[1]), int(wires[2])
        if polarize:
            p1 = int(rng.integers(0, 2))
            p2 = int(rng.integers(0, 2))
        else:
            p1 = 0
            p2 = 0
        gates.append(Gate(target=t, c1=c1, p1=p1, c2=c2, p2=p2))
    return Circuit(n_wires=n_wires, gates=gates)


def emit_mct_dirty(
    target: int,
    controls: Sequence[tuple[int, int]],
    helpers: Sequence[int],
) -> list[Gate]:
    """Compile a multi-control polarized Toffoli using dirty borrowed helpers (Barenco Lemma 7.2).

    XORs `prod_{(w, p) in controls} (x_w ^ p)` into `target` using ONLY 2-control
    Toffoli/CNOT/NOT gates. Every borrowed helper wire in `helpers` is restored to
    its exact initial value, regardless of what value it holds at entry.

    Requires `len(helpers) >= max(0, len(controls) - 2)` and all wires pairwise distinct.
    """
    m = len(controls)
    if m == 0:
        return [Gate(target=target)]
    if m == 1:
        c1, p1 = controls[0]
        return [Gate(target=target, c1=c1, p1=p1)]
    if m == 2:
        (c1, p1), (c2, p2) = controls
        return [Gate(target=target, c1=c1, p1=p1, c2=c2, p2=p2)]

    k = m - 2
    if len(helpers) < k:
        raise ValueError(f"need at least {k} dirty helpers for {m} controls, got {len(helpers)}")

    hs = list(helpers[:k])
    # V-shaped toggle ladder (Barenco et al., Lemma 7.2):
    # Let P_1 = l_0 & l_1, P_j = l_0 & ... & l_j.
    # Four passes toggle `target` iff all controls hold, and cancel every change to `hs`.
    # Pass 1 (down): toggle target from (l_{m-1}, h_{k-1}), then h_{j} from (l_{j+1}, h_{j-1}),
    # then base h_0 from (l_0, l_1).
    # Pass 2 (up): reverse the interior steps to propagate P_{m-2} up into target, then cancel.
    down: list[Gate] = []
    # Top gate writes target using last control and last helper.
    c_last, p_last = controls[m - 1]
    down.append(Gate(target=target, c1=c_last, p1=p_last, c2=hs[k - 1], p2=0))
    # Interior cascade down: h[j] ^= l[j+1] & h[j-1] for j = k-1 down to 1.
    for j in range(k - 1, 0, -1):
        cj, pj = controls[j + 1]
        down.append(Gate(target=hs[j], c1=cj, p1=pj, c2=hs[j - 1], p2=0))
    # Base gate: h[0] ^= l[0] & l[1].
    c0, p0 = controls[0]
    c1, p1 = controls[1]
    base = Gate(target=hs[0], c1=c0, p1=p0, c2=c1, p2=p1)

    # Interior cascade up (excluding target and base).
    interior_up = list(reversed(down[1:]))

    # Sequence:
    #   down[0] (target), down[1..k-1] (cascade down), base, interior_up,
    #   down[0] (target), down[1..k-1] (cascade down), base, interior_up
    # Check:
    # Let h_j be initial dirty values, and l_i = controls[i].
    # After (down, base, interior_up):
    #   - h_0' = h_0 ^ (l_0 & l_1)
    #   - h_1' = h_1 ^ (l_2 & h_0) ^ (l_2 & h_0') = h_1 ^ (l_0 & l_1 & l_2)
    #   - ...
    #   - h_{k-1}' = h_{k-1} ^ (l_0 & ... & l_{m-2})
    #   - target' = target ^ (l_{m-1} & h_{k-1})
    # Second half applies down[0] (target ^= l_{m-1} & h_{k-1}' = target ^ prod l_i),
    # then runs (down[1:], base, interior_up) to restore every h_j back to h_j!
    gates: list[Gate] = []
    gates.extend(down)
    gates.append(base)
    gates.extend(interior_up)
    gates.extend(down)
    gates.append(base)
    gates.extend(interior_up)
    return gates
