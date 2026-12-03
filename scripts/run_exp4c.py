"""Run Experiment 4C (dynamic mask rotation vs K=2 cubic multi-mask) and persist results."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp4c_tail_closing
from crypto_forge.plots import generate_plots


def main() -> None:
    t0 = time.perf_counter()
    rows = run_exp4c_tail_closing()
    elapsed = time.perf_counter() - t0
    print(f"Exp 4C finished in {elapsed:.1f}s")

    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"
    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp4_local_window"]["tail_closing"] = rows
    payload["exp4c_wall_sec"] = round(elapsed, 2)
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    with (out_dir / "exp4c_tail_closing.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("\n=== AGGREGATED EXP 4C (3 seeds, n=16, deg-3, k_max=24) ===")
    for lbl in ["d3_k2_p1", "coupled_c2_k1_r6", "coupled_c2_k2_r0", "coupled_c2_k2_r6"]:
        sub = [r for r in rows if r["label"] == lbl]
        print(
            f"{lbl:18s} | W={sub[0]['width']:3d} gates={int(np.mean([r['gates'] for r in sub])):5d} "
            f"({np.mean([r['gate_overhead'] for r in sub]):5.1f}x) | "
            f"win_k={np.mean([r['win_median_k'] for r in sub]):4.1f} win_rec={100*np.mean([r['win_recovery_rate'] for r in sub]):5.1f}% | "
            f"cone_k={np.mean([r['cone_median_max_k'] for r in sub]):4.1f} p90={np.mean([r['cone_p90_k'] for r in sub]):4.1f} "
            f"over={100*np.mean([r['cone_exceeded_frac'] for r in sub]):5.1f}% "
            f"cone_rec={100*np.mean([r['cone_recovery_rate'] for r in sub]):5.1f}% t={np.mean([r['cone_sec'] for r in sub]):4.2f}s"
        )

    generate_plots(out_dir)


if __name__ == "__main__":
    main()
