"""Run Experiment 5 (deterministic Cayley-expander mixing vs uncapped adaptive-L cone slicing)."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from crypto_forge.benchmark import run_exp5_expander_defense


def _summarize(title: str, rows: list[dict[str, object]]) -> None:
    print(f"\n=== {title} ===")
    labels = ["expander_e2_k1_r0", "expander_e3_k1_r0", "expander_e4_k1_r0", "expander_e3_k1_r6"]
    for lbl in labels:
        for wl in (44, 96, 160):
            sub = [r for r in rows if r["label"] == lbl and r["window_len"] == wl]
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
                f"t={np.mean([float(r['cone_sec']) for r in sub]):5.2f}s"
            )
        print("-" * 112)


def main() -> None:
    t0 = time.perf_counter()
    rows_nonoverlap = run_exp5_expander_defense(overlapping=False, max_workers=6)
    t_nonoverlap = time.perf_counter() - t0
    _summarize(
        f"EXP 5A: EXPANDER MIXING vs EXP 4D BASELINE (stride=L, uncapped, 6 seeds, {t_nonoverlap:.1f}s)",
        rows_nonoverlap,
    )

    t1 = time.perf_counter()
    rows_overlap = run_exp5_expander_defense(overlapping=True, max_workers=6)
    t_overlap = time.perf_counter() - t1
    _summarize(
        f"EXP 5B: STRONGER OVERLAPPING SCAN (stride=L/2, uncapped, 6 seeds, {t_overlap:.1f}s)",
        rows_overlap,
    )

    out_dir = Path("results")
    bench_path = out_dir / "benchmarks.json"
    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    payload["exp5_expander_defense"] = {
        "stride_L": rows_nonoverlap,
        "stride_half_L": rows_overlap,
        "wall_sec_stride_L": round(t_nonoverlap, 2),
        "wall_sec_stride_half_L": round(t_overlap, 2),
    }
    bench_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    with (out_dir / "exp5_expander_stride_L.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_nonoverlap[0].keys()))
        w.writeheader()
        w.writerows(rows_nonoverlap)

    with (out_dir / "exp5_expander_stride_half_L.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_overlap[0].keys()))
        w.writeheader()
        w.writerows(rows_overlap)


if __name__ == "__main__":
    main()
