"""Run Experiment 4 (active-wire local-window & dependency-cone scaling) and update plots."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp4_local_window_scaling
from crypto_forge.plots import generate_plots


def main() -> None:
    t0 = time.perf_counter()
    exp4 = run_exp4_local_window_scaling()
    elapsed = time.perf_counter() - t0
    print(f"Exp 4 finished in {elapsed:.1f}s")

    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"
    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp4_local_window"] = exp4
    payload["exp4_wall_sec"] = round(elapsed, 2)
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    for name, table in [
        ("exp4a_width_illusion.csv", exp4["width_illusion"]),
        ("exp4b_coupling_frontier.csv", exp4["coupling_frontier"]),
    ]:
        with (out_dir / name).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(table[0].keys()))
            w.writeheader()
            w.writerows(table)

    saved = generate_plots(out_dir)
    print("Saved plots:", [str(p) for p in saved])

    print("\n=== AGGREGATED EXP 4A (3 seeds, n=16, mask_d3_k1) ===")
    for width in sorted({r["width"] for r in exp4["width_illusion"]}):
        sub = [r for r in exp4["width_illusion"] if r["width"] == width]
        g_mon = sub[0]["global_monomials"]
        win_k = np.mean([r["win_median_k"] for r in sub])
        win_rec = 100.0 * np.mean([r["win_recovery_rate"] for r in sub])
        cone_k = np.mean([r["cone_median_max_k"] for r in sub])
        cone_m = int(np.mean([r["cone_local_monomials"] for r in sub]))
        red = np.mean([r["cone_reduction_ratio"] for r in sub])
        cone_rec = 100.0 * np.mean([r["cone_recovery_rate"] for r in sub])
        cone_t = np.mean([r["cone_sec"] for r in sub])
        print(
            f"W={width:3d} | global_M={g_mon:>10,} | "
            f"win_k={win_k:4.1f} win_rec={win_rec:5.1f}% | "
            f"cone_k={cone_k:4.1f} cone_M={cone_m:>5,} red={red:>7.1f}x "
            f"cone_rec={cone_rec:5.1f}% t={cone_t:4.2f}s"
        )

    print("\n=== AGGREGATED EXP 4B (3 seeds, n=16, P=4, mask_d3) ===")
    order = [
        "whole_fire",
        "unit_uncoupled",
        "unit_coupled_c1",
        "unit_coupled_c2",
        "unit_coupled_c4",
        "unit_coupled_c6",
    ]
    for lbl in order:
        sub = [r for r in exp4["coupling_frontier"] if r["label"] == lbl]
        w_val = sub[0]["width"]
        gates = int(np.mean([r["gates"] for r in sub]))
        ovh = np.mean([r["gate_overhead"] for r in sub])
        win_k = np.mean([r["win_median_k"] for r in sub])
        win_rec = 100.0 * np.mean([r["win_recovery_rate"] for r in sub])
        cone_k = np.mean([r["cone_median_max_k"] for r in sub])
        p90 = np.mean([r["cone_p90_k"] for r in sub])
        over = 100.0 * np.mean([r["cone_exceeded_frac"] for r in sub])
        cone_rec = 100.0 * np.mean([r["cone_recovery_rate"] for r in sub])
        cone_t = np.mean([r["cone_sec"] for r in sub])
        print(
            f"{lbl:16s} | W={w_val:3d} gates={gates:5d} ({ovh:5.1f}x) | "
            f"win_k={win_k:4.1f} win_rec={win_rec:5.1f}% | "
            f"cone_k={cone_k:4.1f} p90={p90:4.1f} over={over:5.1f}% "
            f"cone_rec={cone_rec:5.1f}% t={cone_t:4.2f}s"
        )


if __name__ == "__main__":
    main()
