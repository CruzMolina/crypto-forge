"""Run Experiment 7: Active-share avoidance (`avoid_active_shares=True`, 0% overhead) & t=3 ablation."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp6_shared_carrier_defense


def _summarize(
    title: str,
    rows: list[dict[str, object]],
    labels: tuple[str, ...],
    window_lens: tuple[int, ...],
) -> None:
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
                f"{lbl:26s} L={wl:3d} gates={int(np.mean([int(r['gates']) for r in sub])):5d} "
                f"({np.mean([float(r['gate_overhead']) for r in sub]):5.0f}x) | "
                f"min_k={min(int(r['cone_min_k']) for r in sub):2d} "
                f"med_k={np.mean([float(r['cone_median_max_k']) for r in sub]):4.1f} "
                f"over={100 * np.mean([float(r['cone_exceeded_frac']) for r in sub]):5.1f}% | "
                f"rec={tot_rec:2d}/{tot_births:2d} ({pct:5.1f}%, {seeds_broken}/{len(sub)}) | "
                f"t={np.mean([float(r['cone_sec']) for r in sub]):6.2f}s",
                flush=True,
            )
        print("-" * 124, flush=True)


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"

    exp7_labels = ("shared_t2_e3_sr2_disjoint", "shared_t3_e3_sr2")

    # Wave 1: Full L in {44, 96, 160} strict deg>=4 `cone` sweep.
    t0 = time.perf_counter()
    rows_cone = run_exp6_shared_carrier_defense(
        labels=exp7_labels,
        window_lens=(44, 96, 160),
        attack_mode="cone",
        overlapping=True,
        exclude_input_degree=3,
        max_workers=6,
    )
    t_cone = time.perf_counter() - t0
    _summarize(
        f"EXP 7A: STRICT deg>=4 CONE (disjoint t=2 & t=3, stride=L/2, 6 seeds, {t_cone:.1f}s)",
        rows_cone,
        exp7_labels,
        (44, 96, 160),
    )
    _write_csv(out_dir / "exp7_strict_deg4_cone.csv", rows_cone)

    # Wave 2: Fast adaptive `pair_cone` at L in {96, 160} for both constructions.
    t1 = time.perf_counter()
    rows_pair = run_exp6_shared_carrier_defense(
        labels=exp7_labels,
        window_lens=(96, 160),
        attack_mode="pair_cone",
        overlapping=True,
        exclude_input_degree=3,
        max_workers=6,
    )
    _summarize(
        f"EXP 7B-1: ADAPTIVE PAIR-CONE L in {{96, 160}} ({time.perf_counter() - t1:.1f}s)",
        rows_pair,
        exp7_labels,
        (96, 160),
    )
    _write_csv(out_dir / "exp7_strict_deg4_pair_cone.csv", rows_pair)

    # Wave 3: Decisive L = 44 adaptive `pair_cone` stress test on 0%-overhead disjoint t=2.
    t2 = time.perf_counter()
    rows_pair_l44 = run_exp6_shared_carrier_defense(
        labels=("shared_t2_e3_sr2_disjoint",),
        window_lens=(44,),
        attack_mode="pair_cone",
        overlapping=True,
        exclude_input_degree=3,
        max_workers=6,
    )
    rows_pair.extend(rows_pair_l44)
    t_pair = time.perf_counter() - t1
    _summarize(
        f"EXP 7B: FULL ADAPTIVE PAIR-CONE SUMMARY (L=44 disjoint t=2 took {time.perf_counter() - t2:.1f}s, total {t_pair:.1f}s)",
        rows_pair,
        exp7_labels,
        (44, 96, 160),
    )
    _write_csv(out_dir / "exp7_strict_deg4_pair_cone.csv", rows_pair)

    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp7_active_share_avoidance"] = {
        "strict_deg4_cone_stride_half_L": rows_cone,
        "strict_deg4_pair_cone_stride_half_L": rows_pair,
        "wall_sec_cone": round(t_cone, 2),
        "wall_sec_pair_cone": round(t_pair, 2),
    }
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
