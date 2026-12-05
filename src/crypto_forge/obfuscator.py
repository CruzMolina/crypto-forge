"""Reversible circuit obfuscators implementing local mixing, degree-r masking, and parallel cover work.

Every obfuscator produces an `ObfuscatedCircuit` satisfying the honest-slice contract:
    G(x, 0^{W - n})[answer_slice] == C(x)   for all x in {0, 1}^n,
while using only 0-, 1-, and 2-control reversible gates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from crypto_forge.circuit import Circuit, Gate, emit_mct_dirty, random_reversible_circuit


@dataclass(slots=True)
class ObfuscatedCircuit:
    """Published obfuscated circuit with metadata for cryptanalysis evaluation."""

    name: str
    circuit: Circuit
    n_logical: int
    answer_slice: slice
    metadata: dict[str, int | float | str]

    def eval_honest(self, x_bitsliced: np.ndarray) -> np.ndarray:
        return self.circuit.eval_honest_slice(x_bitsliced, self.answer_slice)


def _commutation_shuffle(gates: list[Gate], n_swaps: int, rng: np.random.Generator) -> list[Gate]:
    """Randomly bubble adjacent commuting gates past each other (functionality-preserving)."""
    out = list(gates)
    m = len(out)
    if m < 2 or n_swaps <= 0:
        return out
    for _ in range(n_swaps):
        idx = int(rng.integers(0, m - 1))
        if out[idx].commutes_with(out[idx + 1]):
            out[idx], out[idx + 1] = out[idx + 1], out[idx]
    return out


def obfuscate_local_mix(
    secret: Circuit,
    mix_pairs: int | None = None,
    shuffle_swaps: int | None = None,
    seed: int = 0,
) -> ObfuscatedCircuit:
    """Naive W = n local mixing: random identity-pair insertion and commutation shuffling."""
    rng = np.random.default_rng(seed)
    n = secret.n_wires
    n_pairs = mix_pairs if mix_pairs is not None else max(len(secret), 2 * n)
    n_swaps = shuffle_swaps if shuffle_swaps is not None else 4 * (len(secret) + 2 * n_pairs)

    gates = list(secret.gates)
    for _ in range(n_pairs):
        wires = rng.choice(n, size=3, replace=False)
        g = Gate(
            target=int(wires[0]),
            c1=int(wires[1]),
            p1=int(rng.integers(0, 2)),
            c2=int(wires[2]),
            p2=int(rng.integers(0, 2)),
        )
        pos = int(rng.integers(0, len(gates) + 1))
        gates.insert(pos, g)
        gates.insert(pos + 1, g)

    gates = _commutation_shuffle(gates, n_swaps, rng)
    return ObfuscatedCircuit(
        name="local_mix",
        circuit=Circuit(n_wires=n, gates=gates),
        n_logical=n,
        answer_slice=slice(0, n),
        metadata={
            "construction": "local_mix",
            "width": n,
            "mask_degree": 0,
            "mask_count": 0,
            "parallel_copies": 1,
            "mix_pairs": n_pairs,
            "gate_count": len(gates),
        },
    )


def _merge_controls(
    c_a: Sequence[tuple[int, int]], c_b: Sequence[tuple[int, int]]
) -> list[tuple[int, int]] | None:
    """Merge and interleave two literal conjunctions so no mask monomial sits as a prefix."""
    interleaved: list[tuple[int, int]] = []
    max_len = max(len(c_a), len(c_b))
    for i in range(max_len):
        if i < len(c_a):
            interleaved.append(c_a[i])
        if i < len(c_b):
            interleaved.append(c_b[i])
    seen: dict[int, int] = {}
    out: list[tuple[int, int]] = []
    for w, p in interleaved:
        if w in seen:
            if seen[w] != p:
                return None
        else:
            seen[w] = p
            out.append((w, p))
    return out


def _sample_monomials(
    serving: Sequence[int],
    degree: int,
    count: int,
    rng: np.random.Generator,
    exclude_set: set[tuple[int, ...]] | None = None,
) -> list[tuple[int, ...]]:
    """Sample `count` distinct sorted degree-`degree` tuples of wires from `serving`."""
    if degree == 0 or count == 0:
        return []
    if len(serving) < degree:
        raise ValueError(f"need at least {degree} serving band wires, got {len(serving)}")
    chosen: list[tuple[int, ...]] = []
    seen = set(exclude_set) if exclude_set else set()
    attempts = 0
    max_attempts = 200 * count + 100
    while len(chosen) < count:
        attempts += 1
        if attempts > max_attempts:
            raise RuntimeError("exhausted distinct monomials in serving band")
        pick = tuple(sorted(int(w) for w in rng.choice(serving, size=degree, replace=False)))
        if pick not in seen:
            seen.add(pick)
            chosen.append(pick)
    return chosen


def _emit_band_seeding(
    data_wires: Sequence[int],
    band_wires: Sequence[int],
    n_gates: int,
    rng: np.random.Generator,
) -> list[Gate]:
    """Mix input register nonlinearly into band wires without modifying `data_wires`.

    Uses balanced CNOT+Toffoli warmup sweeps so every band wire is balanced (~50% weight)
    and high-degree, preventing degenerate zero-product masks (`b_a & b_b == 0`).
    """
    gates: list[Gate] = []
    all_src = list(data_wires) + list(band_wires)
    n_data = len(data_wires)
    # Pass 1: seed each band wire with a balanced linear XOR of one data wire + a nonlinear Toffoli.
    for idx, bw in enumerate(band_wires):
        d1 = data_wires[idx % n_data]
        d2 = data_wires[(idx * 5 + 1) % n_data]
        d3 = data_wires[(idx * 7 + 2) % n_data]
        gates.append(Gate(target=bw, c1=d1, p1=int(rng.integers(0, 2))))
        if d2 != d3:
            gates.append(
                Gate(
                    target=bw,
                    c1=d2,
                    p1=int(rng.integers(0, 2)),
                    c2=d3,
                    p2=int(rng.integers(0, 2)),
                )
            )
    # Pass 2: 4 full nonlinear warmup sweeps touching every band wire deterministically.
    for _sweep in range(4):
        for bw in band_wires:
            while True:
                c1, c2 = rng.choice(all_src, size=2, replace=False)
                c1, c2 = int(c1), int(c2)
                if c1 != bw and c2 != bw:
                    break
            gates.append(
                Gate(
                    target=bw,
                    c1=c1,
                    p1=int(rng.integers(0, 2)),
                    c2=c2,
                    p2=int(rng.integers(0, 2)),
                )
            )
    # Pass 3: additional random 2-control Toffolis writing only to band wires.
    for _ in range(n_gates):
        t = int(rng.choice(band_wires))
        while True:
            c1, c2 = rng.choice(all_src, size=2, replace=False)
            c1, c2 = int(c1), int(c2)
            if c1 != t and c2 != t:
                break
        gates.append(
            Gate(
                target=t,
                c1=c1,
                p1=int(rng.integers(0, 2)),
                c2=c2,
                p2=int(rng.integers(0, 2)),
            )
        )
    return gates


def _emit_closing_scramble(
    scramble_targets: Sequence[int],
    all_wires: Sequence[int],
    n_gates: int,
    rng: np.random.Generator,
) -> list[Gate]:
    """Scramble non-answer wires (data + band) at output without touching answer wires."""
    gates: list[Gate] = []
    if len(scramble_targets) == 0 or len(all_wires) < 3:
        return gates
    for _ in range(n_gates):
        t = int(rng.choice(scramble_targets))
        while True:
            c1, c2 = rng.choice(all_wires, size=2, replace=False)
            c1, c2 = int(c1), int(c2)
            if c1 != t and c2 != t:
                break
        gates.append(
            Gate(
                target=t,
                c1=c1,
                p1=int(rng.integers(0, 2)),
                c2=c2,
                p2=int(rng.integers(0, 2)),
            )
        )
    return gates


def _compile_masked_fire_units(
    gate: Gate,
    data_wires: Sequence[int],
    masks: dict[int, list[tuple[int, ...]]],
    helper_pool: Sequence[int],
    rng: np.random.Generator,
) -> list[list[Gate]]:
    """Compile a logical gate into atomic MCT units (each cleanly restoring dirty helpers)."""
    t_phys = data_wires[gate.target]
    if gate.c1 < 0:
        return [[Gate(target=t_phys)]]

    terms1: list[list[tuple[int, int]]] = [[(data_wires[gate.c1], gate.p1)]]
    for mon in masks[gate.c1]:
        terms1.append([(w, 0) for w in mon])

    if gate.c2 < 0:
        units = terms1
    else:
        terms2: list[list[tuple[int, int]]] = [[(data_wires[gate.c2], gate.p2)]]
        for mon in masks[gate.c2]:
            terms2.append([(w, 0) for w in mon])
        units = []
        for u in terms1:
            for v in terms2:
                merged = _merge_controls(u, v)
                if merged is not None:
                    units.append(merged)

    perm = rng.permutation(len(units))
    emitted_units: list[list[Gate]] = []
    for idx in perm:
        ctrls = units[int(idx)]
        forbidden = {t_phys} | {w for w, _ in ctrls}
        avail = [w for w in helper_pool if w not in forbidden]
        k_need = max(0, len(ctrls) - 2)
        if len(avail) < k_need:
            raise ValueError(
                f"insufficient dirty helpers: need {k_need}, have {len(avail)} "
                f"(increase band_wires)"
            )
        picked = [int(w) for w in rng.choice(avail, size=k_need, replace=False)] if k_need > 0 else []
        emitted_units.append(emit_mct_dirty(t_phys, ctrls, picked))
    return emitted_units


def _compile_masked_fire(
    gate: Gate,
    data_wires: Sequence[int],
    masks: dict[int, list[tuple[int, ...]]],
    helper_pool: Sequence[int],
    rng: np.random.Generator,
) -> list[Gate]:
    """Compile a logical gate on masked carriers without unmasking any operand."""
    return [
        g
        for unit in _compile_masked_fire_units(gate, data_wires, masks, helper_pool, rng)
        for g in unit
    ]


def obfuscate_masked_band(
    secret: Circuit,
    mask_degree: int = 2,
    mask_count: int = 1,
    band_wires: int | None = None,
    seed_gates: int | None = None,
    growth_per_fire: int = 2,
    close_gates: int | None = None,
    shuffle_swaps: int = 0,
    seed: int = 0,
) -> ObfuscatedCircuit:
    """Width-expanded degree-r multi-mask reversible obfuscation (inspired by Local-Mixing Stage 2).

    Layout on W = 2n + B wires:
      - 0 .. n-1:         data register carrying x_i = d_i ^ sum_{q=1}^{K} prod(m_{i,q})
      - n .. 2n-1:        answer register (starts 0^n, receives C(x) at end)
      - 2n .. 2n+B-1:     nonlinear band register (split into serving + growing/helper banks)

    The honest slice is (x, 0^{W-n}) -> (junk, C(x), junk).
    """
    if mask_degree < 1 or mask_degree > 3:
        raise ValueError("mask_degree must be 1, 2, or 3")
    rng = np.random.default_rng(seed)
    n = secret.n_wires
    # Minimum band size: enough serving wires for distinct monomials + enough dirty helpers
    # (max control count in a fire is 2 * mask_degree, needing 2 * mask_degree - 2 helpers).
    min_serving = max(n, mask_degree + 4)
    min_helpers = max(6, 2 * mask_degree + 2)
    b_wires = band_wires if band_wires is not None else max(2 * n, min_serving + min_helpers)
    if b_wires < min_serving + min_helpers:
        b_wires = min_serving + min_helpers

    total_wires = 2 * n + b_wires
    data_wires = list(range(0, n))
    ans_wires = list(range(n, 2 * n))
    all_band = list(range(2 * n, total_wires))
    split = max(min_serving, b_wires // 2)
    if b_wires - split < min_helpers:
        split = b_wires - min_helpers
    serving = all_band[:split]
    growing = all_band[split:]

    gates: list[Gate] = []

    # 1. Seed band wires nonlinearly from input register `0..n-1`.
    n_seed = seed_gates if seed_gates is not None else 3 * b_wires
    gates.extend(_emit_band_seeding(data_wires, all_band, n_seed, rng))

    # 2. Sample K persistent degree-r masks per logical wire from the serving bank and apply them.
    masks: dict[int, list[tuple[int, ...]]] = {}
    used_globally: set[tuple[int, ...]] = set()
    for i in range(n):
        mons = _sample_monomials(serving, mask_degree, mask_count, rng)
        masks[i] = mons
        used_globally.update(mons)
        for mon in mons:
            ctrls = [(w, 0) for w in mon]
            k_need = max(0, len(ctrls) - 2)
            picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
            gates.extend(emit_mct_dirty(data_wires[i], ctrls, picked))

    # 3. Compile each gate of C as a masked fire, interleaved with nonlinear growth on `growing`.
    for g in secret.gates:
        gates.extend(_compile_masked_fire(g, data_wires, masks, growing, rng))
        # Evolve growing band wires nonlinearly (never touching serving wires or data wires).
        if growth_per_fire > 0 and len(growing) >= 3:
            for _ in range(growth_per_fire):
                w3 = rng.choice(growing, size=3, replace=False)
                gates.append(
                    Gate(
                        target=int(w3[0]),
                        c1=int(w3[1]),
                        p1=int(rng.integers(0, 2)),
                        c2=int(w3[2]),
                        p2=int(rng.integers(0, 2)),
                    )
                )

    # 4. Extract C(x) into answer register `n..2n-1` without ever unmasking `data_wires`.
    for i in range(n):
        gates.append(Gate(target=ans_wires[i], c1=data_wires[i], p1=0))
        for mon in masks[i]:
            ctrls = [(w, 0) for w in mon]
            k_need = max(0, len(ctrls) - 2)
            picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
            gates.extend(emit_mct_dirty(ans_wires[i], ctrls, picked))

    # 5. Closing scramble on data + band wires so output is `(junk, C(x), junk)`.
    n_close = close_gates if close_gates is not None else 2 * (n + b_wires)
    gates.extend(_emit_closing_scramble(data_wires + all_band, list(range(total_wires)), n_close, rng))

    if shuffle_swaps > 0:
        gates = _commutation_shuffle(gates, shuffle_swaps, rng)

    return ObfuscatedCircuit(
        name=f"mask_d{mask_degree}_k{mask_count}_w{total_wires}",
        circuit=Circuit(n_wires=total_wires, gates=gates),
        n_logical=n,
        answer_slice=slice(n, 2 * n),
        metadata={
            "construction": f"masked_d{mask_degree}",
            "width": total_wires,
            "band_wires": b_wires,
            "mask_degree": mask_degree,
            "mask_count": mask_count,
            "parallel_copies": 1,
            "gate_count": len(gates),
        },
    )


def obfuscate_parallel_cover(
    secret: Circuit,
    n_copies: int = 2,
    mask_degree: int = 2,
    mask_count: int = 1,
    band_per_copy: int | None = None,
    seed: int = 0,
) -> ObfuscatedCircuit:
    """Vitalik's 'parallel cover work': P intertwined masked circuits on one shared wide register.

    Runs 1 real secret circuit C alongside P - 1 decoy reversible circuits of identical size
    across a wide W = (P + 1)*n + B wire register, with shared band seeding, shared serving
    masks, interleaved fires, and a closing scramble leaving only C(x) on `answer_slice`.
    """
    if n_copies < 1:
        raise ValueError("n_copies must be >= 1")
    rng = np.random.default_rng(seed)
    n = secret.n_wires
    n_gates = len(secret)

    # Generate P-1 decoy circuits of the same size as C and place C at a secret slot.
    real_slot = int(rng.integers(0, n_copies))
    circuits: list[Circuit] = []
    for slot in range(n_copies):
        if slot == real_slot:
            circuits.append(secret)
        else:
            circuits.append(random_reversible_circuit(n, n_gates, seed=seed + 1009 * (slot + 1)))

    # Wire layout:
    #   0 .. n-1:             public input x (copied into each slot's working register)
    #   n .. 2n-1:            answer register (holds C(x) at output)
    #   2n .. (2+P)*n-1:      P parallel working data registers (slot s uses [2n + s*n .. 2n + (s+1)*n))
    #   (2+P)*n .. W-1:       shared nonlinear band (serving + growing/helper banks)
    min_serving = max(n_copies * n, mask_degree + 4)
    min_helpers = max(6, 2 * mask_degree + 2)
    b_per = band_per_copy if band_per_copy is not None else max(n, 8)
    b_wires = max(n_copies * b_per, min_serving + min_helpers)

    input_wires = list(range(0, n))
    ans_wires = list(range(n, 2 * n))
    slot_data = [list(range((2 + s) * n, (3 + s) * n)) for s in range(n_copies)]
    band_start = (2 + n_copies) * n
    total_wires = band_start + b_wires
    all_band = list(range(band_start, total_wires))
    split = max(min_serving, b_wires // 2)
    if b_wires - split < min_helpers:
        split = b_wires - min_helpers
    serving = all_band[:split]
    growing = all_band[split:]

    gates: list[Gate] = []

    # 1. Seed shared band nonlinearly from input_wires (leaving input_wires = x).
    gates.extend(_emit_band_seeding(input_wires, all_band, 2 * b_wires, rng))

    # 2. Initialize all P slots with x (XORed into their zeroed working registers) + degree-r masks.
    slot_masks: list[dict[int, list[tuple[int, ...]]]] = []
    for s in range(n_copies):
        masks_s: dict[int, list[tuple[int, ...]]] = {}
        for i in range(n):
            gates.append(Gate(target=slot_data[s][i], c1=input_wires[i], p1=0))
            mons = _sample_monomials(serving, mask_degree, mask_count, rng)
            masks_s[i] = mons
            for mon in mons:
                ctrls = [(w, 0) for w in mon]
                k_need = max(0, len(ctrls) - 2)
                picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
                gates.extend(emit_mct_dirty(slot_data[s][i], ctrls, picked))
        slot_masks.append(masks_s)

    # Scramble the original input wires now that every slot holds a masked copy of x.
    gates.extend(_emit_closing_scramble(input_wires, list(range(total_wires)), 2 * n, rng))

    # 3. Interleave fires across all P parallel circuits in random slot order per step.
    for step in range(n_gates):
        order = rng.permutation(n_copies)
        for s_idx in order:
            s = int(s_idx)
            g = circuits[s].gates[step]
            gates.extend(_compile_masked_fire(g, slot_data[s], slot_masks[s], growing, rng))
        # Grow shared band between steps.
        if len(growing) >= 3:
            for _ in range(2):
                w3 = rng.choice(growing, size=3, replace=False)
                gates.append(
                    Gate(
                        target=int(w3[0]),
                        c1=int(w3[1]),
                        p1=int(rng.integers(0, 2)),
                        c2=int(w3[2]),
                        p2=int(rng.integers(0, 2)),
                    )
                )

    # 4. Extract only the real slot's output into `ans_wires`.
    for i in range(n):
        gates.append(Gate(target=ans_wires[i], c1=slot_data[real_slot][i], p1=0))
        for mon in slot_masks[real_slot][i]:
            ctrls = [(w, 0) for w in mon]
            k_need = max(0, len(ctrls) - 2)
            picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
            gates.extend(emit_mct_dirty(ans_wires[i], ctrls, picked))

    # 5. Closing scramble across all non-answer wires (input + all P working slots + band).
    non_answer = input_wires + [w for s in range(n_copies) for w in slot_data[s]] + all_band
    gates.extend(_emit_closing_scramble(non_answer, list(range(total_wires)), 2 * len(non_answer), rng))

    return ObfuscatedCircuit(
        name=f"parallel_p{n_copies}_d{mask_degree}_w{total_wires}",
        circuit=Circuit(n_wires=total_wires, gates=gates),
        n_logical=n,
        answer_slice=slice(n, 2 * n),
        metadata={
            "construction": f"parallel_d{mask_degree}",
            "width": total_wires,
            "band_wires": b_wires,
            "mask_degree": mask_degree,
            "mask_count": mask_count,
            "parallel_copies": n_copies,
            "gate_count": len(gates),
        },
    )


class _ExpanderMixer:
    """Deterministic Cayley-expander mixing schedule on a compact shared dirty-helper bank.

    Eliminates both coupon-collector holes (every `m = len(growing)` steps updates every helper
    wire exactly once) and birthday collisions on external controls (cycles through a coprime-
    stride permutation of `external_sources`).

    On each step `t`:
      - `target = growing[t % m]`
      - `c1 = growing[(t + hop) % m]` where `hop` cycles through odd strides coprime to `m`,
        inducing a low-diameter Cayley expander on `Z_m`
      - `c2 = external_sources[ext_pos % E]` advancing with a stride coprime to `E`
    """

    def __init__(
        self,
        growing: Sequence[int],
        external_sources: Sequence[int],
        rng: np.random.Generator,
    ) -> None:
        self.growing = list(growing)
        self.m = len(self.growing)
        if self.m < 3:
            raise ValueError(f"expander helper bank requires at least 3 wires, got {self.m}")
        # Fixed permutation of external sources (data + serving) seeded once per obfuscation.
        perm = rng.permutation(len(external_sources))
        self.ext = [int(external_sources[int(i)]) for i in perm]
        self.e_len = len(self.ext)
        if self.e_len < 1:
            raise ValueError("expander mixer requires at least 1 external source wire")
        # Odd coprime Cayley-graph hops on Z_m (for m=8: [1, 3, 5, 7], diameter 2).
        self.hops = [h for h in range(1, self.m) if math.gcd(h, self.m) == 1]
        # Choose an external stride near E // 3 coprime to E so consecutive injections spread
        # across all parallel slots and serving wires without repeating for E steps.
        cand = max(1, self.e_len // 3)
        while math.gcd(cand, self.e_len) != 1:
            cand += 1
        self.ext_stride = cand
        self.step = 0
        self.ext_cursor = 0
        self.rng = rng

    def emit(self, count: int, forbidden_ext: set[int] | None = None) -> list[Gate]:
        gates: list[Gate] = []
        for _ in range(count):
            sweep = self.step // self.m
            pos = self.step % self.m
            hop = self.hops[sweep % len(self.hops)]
            t_h = self.growing[pos]
            c1 = self.growing[(pos + hop) % self.m]
            c2 = self.ext[self.ext_cursor % self.e_len]
            self.ext_cursor += self.ext_stride
            if forbidden_ext:
                probes = 0
                while c2 in forbidden_ext and probes < self.e_len:
                    c2 = self.ext[self.ext_cursor % self.e_len]
                    self.ext_cursor += self.ext_stride
                    probes += 1
            gates.append(
                Gate(
                    target=t_h,
                    c1=c1,
                    p1=int(self.rng.integers(0, 2)),
                    c2=c2,
                    p2=int(self.rng.integers(0, 2)),
                )
            )
            self.step += 1
        return gates


def obfuscate_interleaved_cover(
    secret: Circuit,
    n_copies: int = 4,
    mask_degree: int = 3,
    mask_count: int = 1,
    interleave_mode: str = "unit_coupled",
    coupling_per_unit: int = 2,
    mask_refresh_interval: int = 0,
    band_per_copy: int | None = None,
    seed: int = 0,
) -> ObfuscatedCircuit:
    """Parallel cover work with explicit control over fire interleaving, coupling & mask rotation.

    Modes
    -----
    - `"whole_fire"`: emits each slot's entire fire contiguously (v0.1 baseline).
    - `"unit_uncoupled"`: interleaves atomic MCT units round-robin across all `P` parallel
      fires, but gives each slot its own disjoint helper sub-pool (blows up `k_win` while
      leaving target backward dependency cones `k_cone` uncoupled).
    - `"unit_coupled"`: interleaves atomic MCT units across all `P` parallel fires using ONE
      shared dirty-helper pool AND injects `coupling_per_unit` random cross-slot nonlinear
      Toffolis writing into the shared helper pool between atomic units (100% functionality-
      preserving because dirty helpers are restored by every Barenco Lemma 7.2 unit).
    - `"unit_expander"`: replaces random coupling with a deterministic Cayley-expander mixing
      schedule (`_ExpanderMixer`) on a compact shared dirty-helper bank (`m = 2*mask_degree + 2`),
      eliminating coupon-collector holes and external-wire birthday collisions to push the
      worst-case *minimum* backward dependency cone above the attacker's algebraic budget.
    - `mask_refresh_interval > 0`: every `mask_refresh_interval` logical steps, rotates every
      slot's active masks via add-new-then-remove-old (`w ^= prod(m_new)`, then `w ^= prod(m_old)`)
      so no logical carrier is ever unmasked in the clear while refreshing algebraic support.
    """
    if interleave_mode not in {"whole_fire", "unit_uncoupled", "unit_coupled", "unit_expander"}:
        raise ValueError(f"unknown interleave_mode: {interleave_mode}")
    if n_copies < 1:
        raise ValueError("n_copies must be >= 1")

    rng = np.random.default_rng(seed)
    n = secret.n_wires
    n_gates = len(secret)

    real_slot = int(rng.integers(0, n_copies))
    circuits: list[Circuit] = []
    for slot in range(n_copies):
        if slot == real_slot:
            circuits.append(secret)
        else:
            circuits.append(random_reversible_circuit(n, n_gates, seed=seed + 1009 * (slot + 1)))

    min_helpers_per_slot = max(6, 2 * mask_degree)
    if interleave_mode == "unit_uncoupled":
        n_serving = max(n_copies * (mask_degree + 3), n)
        n_growing = n_copies * min_helpers_per_slot
    elif interleave_mode == "unit_expander":
        n_serving = max(n_copies * (mask_degree + 3), n)
        # Compact shared helper bank (m = 8 for deg-3) so 1 full Cayley sweep finishes in 8 gates.
        n_growing = max(min_helpers_per_slot + 2, 2 * mask_degree + 2)
    else:
        n_serving = max(n_copies * (mask_degree + 3), n)
        # Keep shared helper pool compact enough that parallel slots genuinely overlap on helpers
        n_growing = max(min_helpers_per_slot + 4, 2 * mask_degree + 4)

    if band_per_copy is not None:
        target_band = n_copies * band_per_copy
        if target_band > n_serving + n_growing:
            n_serving = target_band - n_growing

    b_wires = n_serving + n_growing
    input_wires = list(range(0, n))
    ans_wires = list(range(n, 2 * n))
    slot_data = [list(range((2 + s) * n, (3 + s) * n)) for s in range(n_copies)]
    band_start = (2 + n_copies) * n
    total_wires = band_start + b_wires
    all_band = list(range(band_start, total_wires))
    serving = all_band[:n_serving]
    growing = all_band[n_serving:]

    if interleave_mode == "unit_uncoupled":
        slot_helpers = [
            growing[s * min_helpers_per_slot : (s + 1) * min_helpers_per_slot] for s in range(n_copies)
        ]
    else:
        slot_helpers = [growing for _ in range(n_copies)]

    gates: list[Gate] = []
    gates.extend(_emit_band_seeding(input_wires, all_band, 2 * b_wires, rng))

    slot_masks: list[dict[int, list[tuple[int, ...]]]] = []
    for s in range(n_copies):
        masks_s: dict[int, list[tuple[int, ...]]] = {}
        for i in range(n):
            gates.append(Gate(target=slot_data[s][i], c1=input_wires[i], p1=0))
            mons = _sample_monomials(serving, mask_degree, mask_count, rng)
            masks_s[i] = mons
            for mon in mons:
                ctrls = [(w, 0) for w in mon]
                k_need = max(0, len(ctrls) - 2)
                picked = [int(w) for w in rng.choice(slot_helpers[s], size=k_need, replace=False)] if k_need else []
                gates.extend(emit_mct_dirty(slot_data[s][i], ctrls, picked))
        slot_masks.append(masks_s)

    gates.extend(_emit_closing_scramble(input_wires, list(range(total_wires)), 2 * n, rng))

    external_sources = [w for s in range(n_copies) for w in slot_data[s]] + serving
    all_active_sources = external_sources + growing
    expander = _ExpanderMixer(growing, external_sources, rng) if interleave_mode == "unit_expander" else None
    if expander is not None:
        # Warm up two deterministic Cayley-expander sweeps before the first logical fire so even
        # the very first window sees full worst-case helper entanglement.
        gates.extend(expander.emit(2 * len(growing)))

    def _emit_coupling() -> None:
        if coupling_per_unit <= 0:
            return
        if expander is not None:
            gates.extend(expander.emit(coupling_per_unit))
        elif interleave_mode == "unit_coupled":
            for _ in range(coupling_per_unit):
                t_h = int(rng.choice(growing))
                while True:
                    c1, c2 = rng.choice(all_active_sources, size=2, replace=False)
                    c1, c2 = int(c1), int(c2)
                    if c1 != t_h and c2 != t_h:
                        break
                gates.append(
                    Gate(
                        target=t_h,
                        c1=c1,
                        p1=int(rng.integers(0, 2)),
                        c2=c2,
                        p2=int(rng.integers(0, 2)),
                    )
                )

    for step in range(n_gates):
        order = [int(x) for x in rng.permutation(n_copies)]
        slot_units: dict[int, list[list[Gate]]] = {
            s: _compile_masked_fire_units(circuits[s].gates[step], slot_data[s], slot_masks[s], slot_helpers[s], rng)
            for s in order
        }

        if interleave_mode == "whole_fire":
            for s in order:
                for unit in slot_units[s]:
                    gates.extend(unit)
        else:
            max_u = max(len(u) for u in slot_units.values())
            for u_idx in range(max_u):
                for s in order:
                    if u_idx < len(slot_units[s]):
                        gates.extend(slot_units[s][u_idx])
                        _emit_coupling()

        # Optional dynamic mask rotation (two-phase add-new-then-remove-old, shuffled across all
        # slots/wires with full cross-slot coupling so no carrier is ever unmasked in the clear).
        if mask_refresh_interval > 0 and (step + 1) % mask_refresh_interval == 0 and step + 1 < n_gates:
            new_refresh_units: list[list[Gate]] = []
            old_refresh_units: list[list[Gate]] = []
            for s in range(n_copies):
                for i in range(n):
                    old_mons = slot_masks[s][i]
                    new_mons = _sample_monomials(serving, mask_degree, mask_count, rng, exclude_set=set(old_mons))
                    # Phase 1: apply new mask(s) (wire becomes double-masked).
                    for mon in new_mons:
                        ctrls = [(w, 0) for w in mon]
                        k_need = max(0, len(ctrls) - 2)
                        picked = (
                            [int(w) for w in rng.choice(slot_helpers[s], size=k_need, replace=False)]
                            if k_need
                            else []
                        )
                        new_refresh_units.append(emit_mct_dirty(slot_data[s][i], ctrls, picked))
                    # Phase 2: cancel old mask(s) after all new masks are applied.
                    for mon in old_mons:
                        ctrls = [(w, 0) for w in mon]
                        k_need = max(0, len(ctrls) - 2)
                        picked = (
                            [int(w) for w in rng.choice(slot_helpers[s], size=k_need, replace=False)]
                            if k_need
                            else []
                        )
                        old_refresh_units.append(emit_mct_dirty(slot_data[s][i], ctrls, picked))
                    slot_masks[s][i] = new_mons
            # Shuffle all Phase-1 units across slots/wires, then all Phase-2 units across slots/wires,
            # injecting coupling after every refresh unit.
            for phase_units in (new_refresh_units, old_refresh_units):
                for u_idx in rng.permutation(len(phase_units)):
                    gates.extend(phase_units[int(u_idx)])
                    _emit_coupling()

    for i in range(n):
        gates.append(Gate(target=ans_wires[i], c1=slot_data[real_slot][i], p1=0))
        for mon in slot_masks[real_slot][i]:
            ctrls = [(w, 0) for w in mon]
            k_need = max(0, len(ctrls) - 2)
            picked = [int(w) for w in rng.choice(slot_helpers[real_slot], size=k_need, replace=False)] if k_need else []
            gates.extend(emit_mct_dirty(ans_wires[i], ctrls, picked))

    non_answer = input_wires + [w for s in range(n_copies) for w in slot_data[s]] + all_band
    gates.extend(_emit_closing_scramble(non_answer, list(range(total_wires)), 2 * len(non_answer), rng))

    return ObfuscatedCircuit(
        name=(
            f"interleaved_{interleave_mode}_p{n_copies}_c{coupling_per_unit}"
            f"_k{mask_count}_r{mask_refresh_interval}_d{mask_degree}_w{total_wires}"
        ),
        circuit=Circuit(n_wires=total_wires, gates=gates),
        n_logical=n,
        answer_slice=slice(n, 2 * n),
        metadata={
            "construction": f"interleaved_{interleave_mode}",
            "interleave_mode": interleave_mode,
            "coupling_per_unit": coupling_per_unit if interleave_mode in {"unit_coupled", "unit_expander"} else 0,
            "mask_refresh_interval": mask_refresh_interval,
            "width": total_wires,
            "band_wires": b_wires,
            "mask_degree": mask_degree,
            "mask_count": mask_count,
            "parallel_copies": n_copies,
            "gate_count": len(gates),
        },
    )


def _compile_shared_fire_units(
    gate: Gate,
    slot_shares: Sequence[Sequence[int]],
    masks: dict[int, list[tuple[int, ...]]],
    helper_pool: Sequence[int],
    rng: np.random.Generator,
) -> list[list[Gate]]:
    """Compile a logical gate on `t`-share additively split + degree-r masked carriers.

    Invariant for each logical wire `i`:
        v_i = XOR_{d in slot_shares[i]} d  XOR  XOR_{M in masks[i]} prod(M).
    Each expanded product unit is XORed into a chosen target share in `slot_shares[gate.target]`,
    preserving the additive share invariant while distributing writes across all target shares.
    """
    target_shares = list(slot_shares[gate.target])
    if gate.c1 < 0:
        t_phys = int(target_shares[int(rng.integers(0, len(target_shares)))])
        return [[Gate(target=t_phys)]]

    c1_shares = slot_shares[gate.c1]
    terms1: list[list[tuple[int, int]]] = [[(c1_shares[0], gate.p1)]]
    for d_w in c1_shares[1:]:
        terms1.append([(d_w, 0)])
    for mon in masks[gate.c1]:
        terms1.append([(w, 0) for w in mon])

    if gate.c2 < 0:
        units = terms1
    else:
        c2_shares = slot_shares[gate.c2]
        terms2: list[list[tuple[int, int]]] = [[(c2_shares[0], gate.p2)]]
        for d_w in c2_shares[1:]:
            terms2.append([(d_w, 0)])
        for mon in masks[gate.c2]:
            terms2.append([(w, 0) for w in mon])
        units = []
        for u in terms1:
            for v in terms2:
                merged = _merge_controls(u, v)
                if merged is not None:
                    units.append(merged)

    perm = rng.permutation(len(units))
    n_t = len(target_shares)
    start_share = int(rng.integers(0, n_t))
    emitted_units: list[list[Gate]] = []
    for pos_idx, idx in enumerate(perm):
        ctrls = units[int(idx)]
        t_phys = int(target_shares[(start_share + pos_idx) % n_t])
        forbidden = {t_phys} | {w for w, _ in ctrls}
        avail = [w for w in helper_pool if w not in forbidden]
        k_need = max(0, len(ctrls) - 2)
        if len(avail) < k_need:
            raise ValueError(
                f"insufficient dirty helpers: need {k_need}, have {len(avail)} "
                f"(increase band_wires)"
            )
        picked = [int(w) for w in rng.choice(avail, size=k_need, replace=False)] if k_need > 0 else []
        emitted_units.append(emit_mct_dirty(t_phys, ctrls, picked))
    return emitted_units


def obfuscate_shared_expander(
    secret: Circuit,
    n_copies: int = 4,
    n_shares: int = 2,
    mask_degree: int = 3,
    mask_count: int = 1,
    expander_per_unit: int = 3,
    share_refresh_per_unit: int = 1,
    avoid_active_shares: bool = False,
    band_per_copy: int | None = None,
    seed: int = 0,
) -> ObfuscatedCircuit:
    """Additive `t`-share carrier diffusion + Cayley-expander mixing (Experiment 6).

    Directly addresses the Experiment 5 obstruction (left-boundary window truncation + static
    read-only `serving` masks) via two coupled mechanisms while keeping mask degree fixed at `r`:
      1. Each logical bit `v_{s,i}` is additively shared across `t = n_shares` physical wires
         (`v_{s,i} = XOR_{j<t} d^(j)_{s,i} XOR prod(M_{s,i})`), so no single physical wire holds
         `v_{s,i} XOR prod(M_{s,i})` even at a truncated left window edge.
      2. After every interleaved atomic unit, emits `expander_per_unit` deterministic Cayley-
         expander gates on the compact `growing` bank followed by `share_refresh_per_unit`
         symmetric paired share-refreshes (`d^(a) ^= g1*g2`, `d^(b) ^= g1*g2`, leaving
         `d^(a) XOR d^(b)` identically invariant). Refresh #1 targets the just-written carrier
         across every slot symmetrically using the two most recently Cayley-mixed `growing`
         wires, chaining the carrier's backward cone straight into the expander from the right;
         any additional refreshes sweep all `P*n` carriers via a coprime stride.
    """
    if n_copies < 1:
        raise ValueError("n_copies must be >= 1")
    if n_shares < 2:
        raise ValueError("n_shares must be >= 2")

    rng = np.random.default_rng(seed)
    n = secret.n_wires
    n_gates = len(secret)

    real_slot = int(rng.integers(0, n_copies))
    circuits: list[Circuit] = []
    for slot in range(n_copies):
        if slot == real_slot:
            circuits.append(secret)
        else:
            circuits.append(random_reversible_circuit(n, n_gates, seed=seed + 1009 * (slot + 1)))

    min_helpers_per_slot = max(6, 2 * mask_degree)
    n_serving = max(n_copies * (mask_degree + 3), n)
    n_growing = max(min_helpers_per_slot + 2, 2 * mask_degree + 2)
    if band_per_copy is not None:
        target_band = n_copies * band_per_copy
        if target_band > n_serving + n_growing:
            n_serving = target_band - n_growing

    b_wires = n_serving + n_growing
    input_wires = list(range(0, n))
    ans_wires = list(range(n, 2 * n))

    # Layout: input (n) | answer (n) | P * n * n_shares physical carrier wires | serving | growing
    cursor = 2 * n
    slot_shares: list[list[list[int]]] = []
    all_carrier_wires: list[int] = []
    for _s in range(n_copies):
        shares_s: list[list[int]] = []
        for _i in range(n):
            ws = list(range(cursor, cursor + n_shares))
            cursor += n_shares
            shares_s.append(ws)
            all_carrier_wires.extend(ws)
        slot_shares.append(shares_s)

    band_start = cursor
    total_wires = band_start + b_wires
    all_band = list(range(band_start, total_wires))
    serving = all_band[:n_serving]
    growing = all_band[n_serving:]

    gates: list[Gate] = []
    # 1. Seed shared band nonlinearly from input_wires (leaving input_wires = x).
    gates.extend(_emit_band_seeding(input_wires, all_band, 2 * b_wires, rng))

    # 2. Initialize each carrier's auxiliary shares nonlinearly from all_band, then set share 0 so
    #    XOR_j d^(j)_{s,i} = x_i XOR prod(M_{s,i}).
    slot_masks: list[dict[int, list[tuple[int, ...]]]] = []
    for s in range(n_copies):
        masks_s: dict[int, list[tuple[int, ...]]] = {}
        for i in range(n):
            shares_si = slot_shares[s][i]
            # Seed shares 1..t-1 with balanced linear + nonlinear terms from all_band.
            for j in range(1, n_shares):
                dj = shares_si[j]
                b0 = int(rng.choice(all_band))
                gates.append(Gate(target=dj, c1=b0, p1=int(rng.integers(0, 2))))
                for _ in range(2):
                    c1, c2 = rng.choice(all_band, size=2, replace=False)
                    gates.append(
                        Gate(
                            target=dj,
                            c1=int(c1),
                            p1=int(rng.integers(0, 2)),
                            c2=int(c2),
                            p2=int(rng.integers(0, 2)),
                        )
                    )
            d0 = shares_si[0]
            gates.append(Gate(target=d0, c1=input_wires[i], p1=0))
            for dj in shares_si[1:]:
                gates.append(Gate(target=d0, c1=dj, p1=0))
            mons = _sample_monomials(serving, mask_degree, mask_count, rng)
            masks_s[i] = mons
            for mon in mons:
                ctrls = [(w, 0) for w in mon]
                k_need = max(0, len(ctrls) - 2)
                picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
                gates.extend(emit_mct_dirty(d0, ctrls, picked))
        slot_masks.append(masks_s)

    # Scramble original input wires now that all P slots hold masked, shared copies of x.
    gates.extend(_emit_closing_scramble(input_wires, list(range(total_wires)), 2 * n, rng))

    external_sources = all_carrier_wires + serving
    expander = _ExpanderMixer(growing, external_sources, rng)
    gates.extend(expander.emit(2 * len(growing)))

    # Coprime-stride background sweep over all P * n logical carriers for extra share refreshes.
    all_logical_carriers = [(s, i) for s in range(n_copies) for i in range(n)]
    n_carriers = len(all_logical_carriers)
    bg_perm = [all_logical_carriers[int(idx)] for idx in rng.permutation(n_carriers)]
    bg_stride = max(1, n_carriers // 3)
    while math.gcd(bg_stride, n_carriers) != 1:
        bg_stride += 1
    bg_cursor = 0
    share_pair_tick = 0

    def _emit_paired_refresh(
        carrier_s: int,
        carrier_i: int,
        use_two_growing: bool,
        forbidden_ext: set[int] | None = None,
    ) -> None:
        nonlocal share_pair_tick
        shares_ci = slot_shares[carrier_s][carrier_i]
        a_idx = share_pair_tick % n_shares
        b_idx = (a_idx + 1 + ((share_pair_tick // n_shares) % (n_shares - 1))) % n_shares
        share_pair_tick += 1
        wa, wb = shares_ci[a_idx], shares_ci[b_idx]

        # Pull the most recently updated Cayley-expander wire(s) from `growing`.
        m_g = expander.m
        last_g = expander.growing[(expander.step - 1) % m_g]
        if use_two_growing:
            prev_g = expander.growing[(expander.step - 2) % m_g]
            c1, c2 = last_g, prev_g
        else:
            c1 = last_g
            # Pick next external wire disjoint from {wa, wb, c1} (and optionally active step shares).
            blocked = {wa, wb, c1}
            if forbidden_ext:
                blocked = blocked | forbidden_ext
            ext_w = expander.ext[expander.ext_cursor % expander.e_len]
            expander.ext_cursor += expander.ext_stride
            probes = 0
            while ext_w in blocked and probes < expander.e_len:
                ext_w = expander.ext[expander.ext_cursor % expander.e_len]
                expander.ext_cursor += expander.ext_stride
                probes += 1
            if ext_w in (wa, wb, c1):
                while ext_w in (wa, wb, c1):
                    ext_w = expander.ext[expander.ext_cursor % expander.e_len]
                    expander.ext_cursor += expander.ext_stride
            c2 = ext_w

        p1 = int(rng.integers(0, 2))
        p2 = int(rng.integers(0, 2))
        gates.append(Gate(target=wa, c1=c1, p1=p1, c2=c2, p2=p2))
        gates.append(Gate(target=wb, c1=c1, p1=p1, c2=c2, p2=p2))

    # 3. Interleave shared atomic units across all P slots with expander + paired share refreshes.
    prev_step_share_wires: set[int] = set()
    for step in range(n_gates):
        order = [int(x) for x in rng.permutation(n_copies)]
        active_controls = {
            s: {circuits[s].gates[step].c1, circuits[s].gates[step].c2} for s in range(n_copies)
        }
        forbidden_step_ext: set[int] | None = None
        curr_step_share_wires: set[int] = set()
        if avoid_active_shares:
            # Symmetrically exclude all physical shares of every slot's active (target, c1, c2)
            # carriers (and the immediately preceding step's carriers for boundary windows) from
            # both Cayley-expander and background-refresh external controls so neither can drag a
            # carrier's partner share into the same short window as an active fire unit.
            for s_act in range(n_copies):
                g_act = circuits[s_act].gates[step]
                for log_w in (g_act.target, g_act.c1, g_act.c2):
                    if log_w >= 0:
                        curr_step_share_wires.update(slot_shares[s_act][log_w])
            forbidden_step_ext = curr_step_share_wires | prev_step_share_wires
        slot_units: dict[int, list[list[Gate]]] = {
            s: _compile_shared_fire_units(circuits[s].gates[step], slot_shares[s], slot_masks[s], growing, rng)
            for s in order
        }
        max_u = max(len(u) for u in slot_units.values())
        for u_idx in range(max_u):
            for s in order:
                if u_idx < len(slot_units[s]):
                    gates.extend(slot_units[s][u_idx])
                    if expander_per_unit > 0:
                        gates.extend(expander.emit(expander_per_unit, forbidden_ext=forbidden_step_ext))
                    if share_refresh_per_unit >= 1:
                        _emit_paired_refresh(s, circuits[s].gates[step].target, use_two_growing=True)
                    for _extra in range(max(0, share_refresh_per_unit - 1)):
                        # Only refresh carriers not currently being read as controls of an in-flight fire.
                        for _probe in range(n_carriers):
                            bg_s, bg_i = bg_perm[bg_cursor % n_carriers]
                            bg_cursor += bg_stride
                            if bg_i not in active_controls[bg_s]:
                                _emit_paired_refresh(
                                    bg_s,
                                    bg_i,
                                    use_two_growing=False,
                                    forbidden_ext=forbidden_step_ext,
                                )
                                break
        if avoid_active_shares:
            prev_step_share_wires = curr_step_share_wires

    # 4. Extract only the real slot's logical output (XOR of all shares + degree-r mask) into ans_wires.
    for i in range(n):
        for dj in slot_shares[real_slot][i]:
            gates.append(Gate(target=ans_wires[i], c1=dj, p1=0))
        for mon in slot_masks[real_slot][i]:
            ctrls = [(w, 0) for w in mon]
            k_need = max(0, len(ctrls) - 2)
            picked = [int(w) for w in rng.choice(growing, size=k_need, replace=False)] if k_need else []
            gates.extend(emit_mct_dirty(ans_wires[i], ctrls, picked))

    # 5. Closing scramble across all non-answer wires.
    non_answer = input_wires + all_carrier_wires + all_band
    gates.extend(_emit_closing_scramble(non_answer, list(range(total_wires)), 2 * len(non_answer), rng))

    disjoint_tag = "_disjoint" if avoid_active_shares else ""
    return ObfuscatedCircuit(
        name=(
            f"shared_expander_t{n_shares}_p{n_copies}_e{expander_per_unit}"
            f"_sr{share_refresh_per_unit}{disjoint_tag}_k{mask_count}_d{mask_degree}_w{total_wires}"
        ),
        circuit=Circuit(n_wires=total_wires, gates=gates),
        n_logical=n,
        answer_slice=slice(n, 2 * n),
        metadata={
            "construction": "shared_expander",
            "n_shares": n_shares,
            "expander_per_unit": expander_per_unit,
            "share_refresh_per_unit": share_refresh_per_unit,
            "avoid_active_shares": int(avoid_active_shares),
            "width": total_wires,
            "band_wires": b_wires,
            "mask_degree": mask_degree,
            "mask_count": mask_count,
            "parallel_copies": n_copies,
            "gate_count": len(gates),
        },
    )
