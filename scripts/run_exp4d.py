"""Run Experiment 4D (uncapped 100%-coverage, multi-window-length, 6-seed stress test)."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp4d_full_coverage_stress


def main() -> None:
    t0 = time.perf_counter()
    rows = run_exp4d_full_coverage_stress(max_workers=6)
    elapsed = time.perf_counter() - t0
    print(f"Exp 4D finished in {elapsed:.1f}s ({len(rows)} points)")

    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"
    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp4_local_window"]["full_coverage_stress"] = rows
    payload["exp4d_wall_sec"] = round(elapsed, 2)
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    with (out_dir / "exp4d_full_coverage.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("\n=== AGGREGATED EXP 4D (6 seeds, 100% uncapped candidate scan, deg-3, k_max=24) ===")
    for lbl in ["unit_coupled_c2", "coupled_c2_k1_r6", "coupled_c2_k2_r0", "coupled_c2_k2_r6"]:
        for wl in (44, 96, 160):
            sub = [r for r in rows if r["label"] == lbl and r["window_len"] == wl]
            tot_rec = sum(int(r["cone_recovered_births"]) for r in sub)
            tot_births = sum(int(r["deeper_births"]) for r in sub)
            pct = 100.0 * tot_rec / tot_births if tot_births else 0.0
            print(
                f"{lbl:18s} L={wl:3d} | wins={np.mean([r['windows_scanned'] for r in sub]):5.1f} "
                f"cov={100*np.mean([r['circuit_coverage_frac'] for r in sub]):5.1f}% | "
                f"cone_k={np.mean([r['cone_median_max_k'] for r in sub]):4.1f} "
                f"p90={np.mean([r['cone_p90_k'] for r in sub]):4.1f} "
                f"over={100*np.mean([r['cone_exceeded_frac'] for r in sub]):5.1f}% | "
                f"rec={tot_rec:2d}/{tot_births:2d} ({pct:5.1f}%) | t={np.mean([r['cone_sec'] for r in sub]):5.2f}s"
            )
        print("-" * 100)


if __name__ == "__main__":
    main()
