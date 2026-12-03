"""Publication-grade matplotlib figures for Crypto Forge benchmark results."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def _group_mean(rows: list[dict[str, Any]], key: str, value: str) -> dict[str, float]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        buckets[str(r[key])].append(float(r[value]))
    return {k: float(np.mean(v)) for k, v in buckets.items()}


def generate_plots(results_dir: Path) -> list[Path]:
    """Generate all three scaling figures from `results_dir/benchmarks.json`."""
    data = json.loads((results_dir / "benchmarks.json").read_text(encoding="utf-8"))
    saved: list[Path] = []

    # --- Figure 1: Exposure Phase Transition ---
    exp1 = data["exp1_exposure"]
    order = [
        "raw",
        "local_mix",
        "mask_d1_k1",
        "mask_d2_k1",
        "mask_d2_k2",
        "mask_d3_k1",
        "parallel_p2_d2",
        "parallel_p2_d3",
    ]
    labels = [lbl for lbl in order if any(r["label"] == lbl for r in exp1)]

    direct = _group_mean(exp1, "label", "direct_rate")
    affine = _group_mean(exp1, "label", "affine_rate")
    quad = _group_mean(exp1, "label", "quad_rate")
    post_aff = _group_mean(exp1, "label", "post_resynth_affine_rate")

    x = np.arange(len(labels))
    w = 0.2
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=160)
    ax.bar(x - 1.5 * w, [100 * direct[k] for k in labels], w, label="Direct exposure")
    ax.bar(x - 0.5 * w, [100 * affine[k] for k in labels], w, label="Degree-1 Affine GF(2)")
    ax.bar(x + 0.5 * w, [100 * quad[k] for k in labels], w, label="Degree-2 Tensor-Power GF(2)")
    ax.bar(x + 1.5 * w, [100 * post_aff[k] for k in labels], w, label="Post-Resynthesis Affine")

    ax.set_ylabel("Deeper Secret Births Exposed (%)")
    ax.set_title("Algebraic Exposure Phase Transition Across Reversible Obfuscation Schemes")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=20, ha="right")
    ax.set_ylim(0, 112)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper right", frameon=True)
    fig.tight_layout()
    p1 = results_dir / "fig1_exposure_phase_transition.png"
    fig.savefig(p1)
    plt.close(fig)
    saved.append(p1)

    # --- Figure 2: Tensor-Power GF(2) Elimination Width Scaling ---
    exp2 = data["exp2_tensor_scaling"]
    meas = exp2["measurements"]
    fits = exp2["fits"]
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=160)
    colors = {1: "#1f77b4", 2: "#ff7f0e", 3: "#d62728"}
    for deg in (1, 2, 3):
        pts = [m for m in meas if m["degree"] == deg]
        ws = np.array([p["width"] for p in pts], dtype=float)
        ts = np.array([max(p["elim_sec"], 1e-6) for p in pts], dtype=float)
        f = fits[f"deg_{deg}"]
        ax.loglog(
            ws,
            ts,
            "o-",
            color=colors[deg],
            linewidth=2,
            markersize=6,
            label=(
                f"Degree {deg}: empirical W^{f['empirical_exponent_alpha']:.2f} "
                f"(theory W^{int(f['theoretical_exponent'])}, "
                f"2^80 ops @ W={f['width_2pow80_bitops']:,})"
            ),
        )
    ax.set_xlabel("Circuit Width W (wires)")
    ax.set_ylabel("Single-Cut GF(2) Elimination Time (s, M2 Pro)")
    ax.set_title("Tensor-Power GF(2) Gaussian Elimination Scaling vs. Circuit Width")
    ax.grid(True, which="both", alpha=0.25)
    ax.legend(loc="lower right", frameon=True)
    fig.tight_layout()
    p2 = results_dir / "fig2_tensor_power_scaling.png"
    fig.savefig(p2)
    plt.close(fig)
    saved.append(p2)

    # --- Figure 3: CDCL SAT Preimage Inversion Scaling ---
    exp3 = data["exp3_sat_scaling"]
    sat_order = ["raw", "local_mix", "mask_d1_k1", "mask_d2_k1", "mask_d3_k1", "parallel_p2_d2"]
    widths_n = sorted({int(r["n_logical"]) for r in exp3})
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=160)
    for lbl in sat_order:
        ys = []
        for n in widths_n:
            vals = [max(1, int(r["conflicts"])) for r in exp3 if r["label"] == lbl and r["n_logical"] == n]
            ys.append(float(np.median(vals)) if vals else np.nan)
        ax.semilogy(widths_n, ys, "o-", linewidth=2, markersize=6, label=lbl)
    ax.set_xlabel("Logical Input Width n (bits)")
    ax.set_ylabel("Median CaDiCaL195 Conflicts (log scale)")
    ax.set_title("CDCL SAT Preimage Inversion Hardness vs. Obfuscation Construction")
    ax.set_xticks(widths_n)
    ax.grid(True, which="both", alpha=0.25)
    ax.legend(loc="upper left", frameon=True)
    fig.tight_layout()
    p3 = results_dir / "fig3_sat_preimage_scaling.png"
    fig.savefig(p3)
    plt.close(fig)
    saved.append(p3)

    return saved
