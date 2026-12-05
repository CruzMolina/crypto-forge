"""Run Experiment 6 (strict deg>=4 births: Exp 4D/5B vs additive t-share carrier diffusion)."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp6_shared_carrier_defense


def _summarize(title: str, rows: list[dict[str, object]], labels: tuple[str, ...], window_lens: tuple[int, ...]) -> None:
    print(f"\n=== {title} ===", flush=True)
    for lbl in labels:
        for wl in window_lens:
            sub = [r for r in rows if r["label"] == lbl and r["window_len"] == wl]
            if not sub:
                continue
            tot_rec = sum(int(r["cone_recovered_births"]) for r in sub)
            tot_births = sum(int(r["deeper_births"]) for r in sub)
            seeds_broken = sum(1 for r in sub if int(r["cone_recovered_births"]) > 0)
            pct = 100.0 * tot_rec / tot_births if tot_births else 0.0
            print(
                f"{lbl:18s} L={wl:3d} gates={int(np.mean([int(r['gates']) for r in sub])):5d} "
                f"({np.mean([float(r['gate_overhead']) for r in sub]):5.0f}x) | "
                f"min_k={min(int(r['cone_min_k']) for r in sub):2d} "
                f"med_k={np.mean([float(r['cone_median_max_k']) for r in sub]):4.1f} "
                f"over={100 * np.mean([float(r['cone_exceeded_frac']) for r in sub]):5.1f}% | "
                f"rec={tot_rec:2d}/{tot_births:2d} ({pct:5.1f}%, {seeds_broken}/{len(sub)}) | "
                f"t={np.mean([float(r['cone_sec']) for r in sub]):5.2f}s",
                flush=True,
            )
        print("-" * 116, flush=True)


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"

    # Exp 6B first: adaptive pair_cone attack at L in {96, 160} on the 4 expander/shared configs,
    # plus the targeted L = 44 stress test on the strongest defense (`shared_t2_e3_sr2`).
    pair_labels = ("expander_e3_k1_r0", "shared_t2_e3_sr0", "shared_t2_e3_sr1", "shared_t2_e3_sr2")
    t1 = time.perf_counter()
    rows_pair = run_exp6_shared_carrier_defense(
        labels=pair_labels,
        window_lens=(96, 160),
        attack_mode="pair_cone",
        overlapping=True,
        exclude_input_degree=3,
        max_workers=8,
    )
    rows_pair.extend(
        run_exp6_shared_carrier_defense(
            labels=("shared_t2_e3_sr2",),
            window_lens=(44,),
            attack_mode="pair_cone",
            overlapping=True,
            exclude_input_degree=3,
            max_workers=6,
        )
    )
    t_pair = time.perf_counter() - t1
    _summarize(
        f"EXP 6B: ADAPTIVE PAIR-MERGED CONE ATTACK (strict deg>=4, stride=L/2, 6 seeds, {t_pair:.1f}s)",
        rows_pair,
        pair_labels,
        (44, 96, 160),
    )
    _write_csv(out_dir / "exp6_strict_deg4_pair_cone.csv", rows_pair)

    # Exp 6A (full 3-window L in {44, 96, 160} strict deg>=4 cone showdown across Exp 4D/5B/6).
    cone_labels = (
        "unit_coupled_c2",
        "coupled_c2_k2_r6",
        "expander_e3_k1_r0",
        "shared_t2_e3_sr0",
        "shared_t2_e3_sr1",
        "shared_t2_e3_sr2",
    )
    t0 = time.perf_counter()
    rows_cone = run_exp6_shared_carrier_defense(
        labels=cone_labels,
        window_lens=(44, 96, 160),
        attack_mode="cone",
        overlapping=True,
        exclude_input_degree=3,
        max_workers=8,
    )
    t_cone = time.perf_counter() - t0
    _summarize(
        f"EXP 6A: STRICT deg>=4 CONE SHOWDOWN (Exp 4D vs 5B vs 6, stride=L/2, 6 seeds, {t_cone:.1f}s)",
        rows_cone,
        cone_labels,
        (44, 96, 160),
    )
    _write_csv(out_dir / "exp6_strict_deg4_cone.csv", rows_cone)

    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp6_shared_carrier_defense"] = {
        "strict_deg4_cone_stride_half_L": rows_cone,
        "strict_deg4_pair_cone_stride_half_L": rows_pair,
        "wall_sec_cone": round(t_cone, 2),
        "wall_sec_pair_cone": round(t_pair, 2),
    }
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
