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
    """Generate all four scaling figures from `results_dir/benchmarks.json`."""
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

    # --- Figure 4: Active-Wire Local-Window & Dependency-Cone Scaling ---
    if "exp4_local_window" in data:
        exp4 = data["exp4_local_window"]
        w_rows = exp4["width_illusion"]
        c_rows = exp4["coupling_frontier"]
        d_rows = exp4.get("full_coverage_stress", [])
        t_rows = exp4.get("tail_closing", [])

        n_panels = 3 if (d_rows or t_rows) else 2
        fig, axes = plt.subplots(1, n_panels, figsize=(6.3 * n_panels, 5.3), dpi=160)
        ax1, ax2 = axes[0], axes[1]

        # Panel A: Width Illusion (global M(W,3) vs local k_cone & recovery)
        widths = sorted({int(r["width"]) for r in w_rows})
        win_ks = [float(np.mean([r["win_median_k"] for r in w_rows if r["width"] == w])) for w in widths]
        cone_ks = [float(np.mean([r["cone_median_max_k"] for r in w_rows if r["width"] == w])) for w in widths]
        cone_rec = [100.0 * float(np.mean([r["cone_recovery_rate"] for r in w_rows if r["width"] == w])) for w in widths]
        win_rec = [100.0 * float(np.mean([r["win_recovery_rate"] for r in w_rows if r["width"] == w])) for w in widths]

        ax1.plot(widths, win_ks, "s--", color="#ff7f0e", linewidth=2, label="Naive window ($k_{win}$)")
        ax1.plot(widths, cone_ks, "o-", color="#d62728", linewidth=2.4, label="Dependency cone ($k_{cone}$)")
        ax1.axhline(24, color="#555555", linestyle=":", linewidth=1.4, label="Cubic budget ($k_{max}=24$)")
        ax1.set_xlabel("Global Circuit Width $W$ (wires)")
        ax1.set_ylabel("Median Local Active Wires ($k$)")
        ax1.set_title("A. Width Paradox ($n=16$, deg-3)")
        ax1.grid(True, alpha=0.25)

        ax1b = ax1.twinx()
        ax1b.bar([w - 4 for w in widths], win_rec, width=7, alpha=0.22, color="#ff7f0e", label="Window rec (%)")
        ax1b.bar([w + 4 for w in widths], cone_rec, width=7, alpha=0.28, color="#d62728", label="Cone rec (%)")
        ax1b.set_ylabel("Deeper Births Recovered (%)")
        ax1b.set_ylim(0, 105)
        h1, l1 = ax1.get_legend_handles_labels()
        h2, l2 = ax1b.get_legend_handles_labels()
        ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=7.5, frameon=True)

        # Panel B: Parallel Cover & Coupling Frontier (P=4, mask_d3)
        c_order = [
            "whole_fire",
            "unit_uncoupled",
            "unit_coupled_c1",
            "unit_coupled_c2",
            "unit_coupled_c4",
            "unit_coupled_c6",
        ]
        c_labels = [lbl for lbl in c_order if any(r["label"] == lbl for r in c_rows)]
        cx = np.arange(len(c_labels))
        c_win_k = [float(np.mean([r["win_median_k"] for r in c_rows if r["label"] == lbl])) for lbl in c_labels]
        c_cone_k = [float(np.mean([r["cone_median_max_k"] for r in c_rows if r["label"] == lbl])) for lbl in c_labels]
        c_cone_rec = [
            100.0 * float(np.mean([r["cone_recovery_rate"] for r in c_rows if r["label"] == lbl])) for lbl in c_labels
        ]
        c_win_rec = [
            100.0 * float(np.mean([r["win_recovery_rate"] for r in c_rows if r["label"] == lbl])) for lbl in c_labels
        ]

        ax2.plot(cx, c_win_k, "s--", color="#ff7f0e", linewidth=2, label="$k_{win}$ (naive window)")
        ax2.plot(cx, c_cone_k, "o-", color="#1f77b4", linewidth=2.4, label="$k_{cone}$ (dependency slice)")
        ax2.axhline(24, color="#555555", linestyle=":", linewidth=1.4, label="Cubic budget ($k_{max}=24$)")
        ax2.set_xticks(cx)
        ax2.set_xticklabels(c_labels, rotation=24, ha="right", fontsize=8.5)
        ax2.set_ylabel("Median Active Wires ($k$)")
        ax2.set_title("B. Parallel Cover ($P=4$): Interleaving vs. Coupling")
        ax2.grid(True, alpha=0.25)

        ax2b = ax2.twinx()
        ax2b.bar(cx - 0.16, c_win_rec, width=0.3, alpha=0.25, color="#ff7f0e", label="Window rec (%)")
        ax2b.bar(cx + 0.16, c_cone_rec, width=0.3, alpha=0.30, color="#1f77b4", label="Cone rec (%)")
        ax2b.set_ylabel("Deeper Births Recovered (%)")
        ax2b.set_ylim(0, 105)
        h3, l3 = ax2.get_legend_handles_labels()
        h4, l4 = ax2b.get_legend_handles_labels()
        ax2.legend(h3 + h4, l3 + l4, loc="upper left", fontsize=7.5, frameon=True)

        # Panel C: Exp 4D (preferred: 100% uncapped full-coverage adaptive-window stress test, 6 seeds, N=54)
        if d_rows:
            ax3 = axes[2]
            d_specs = [
                ("c2_k1\n(184x)", "unit_coupled_c2"),
                ("c2_k1_r6\n(291x)", "coupled_c2_k1_r6"),
                ("c2_k2\n(471x)", "coupled_c2_k2_r0"),
                ("c2_k2_r6\n(684x)", "coupled_c2_k2_r6"),
            ]
            dx = np.arange(len(d_specs))
            bar_w = 0.25
            win_lens = [44, 96, 160]
            win_colors = {44: "#4e79a7", 96: "#d62728", 160: "#7f7f7f"}

            for offset_i, wl in enumerate(win_lens):
                pcts = []
                counts = []
                for _, key in d_specs:
                    sub = [r for r in d_rows if r["label"] == key and int(r["window_len"]) == wl]
                    rec = sum(int(r["cone_recovered_births"]) for r in sub)
                    tot = sum(int(r["deeper_births"]) for r in sub)
                    pcts.append(100.0 * rec / tot if tot else 0.0)
                    counts.append((rec, tot))
                xpos = dx + (offset_i - 1) * bar_w
                ax3.bar(xpos, pcts, width=bar_w, color=win_colors[wl], alpha=0.82, label=f"Full scan $L={wl}$")
                if wl in (44, 96):
                    for x_val, pct_val, (rec, tot) in zip(xpos, pcts, counts):
                        ax3.text(
                            x_val,
                            pct_val + 0.9,
                            f"{rec}/{tot}",
                            ha="center",
                            va="bottom",
                            fontsize=7.2,
                            fontweight="bold",
                        )

            # Overlay % of cones exceeding k_max=24 at L=96 on right axis (proving small-cone tail breaks!)
            over_96 = [
                100.0
                * float(
                    np.mean(
                        [
                            r["cone_exceeded_frac"]
                            for r in d_rows
                            if r["label"] == key and int(r["window_len"]) == 96
                        ]
                    )
                )
                for _, key in d_specs
            ]
            ax3.set_xticks(dx)
            ax3.set_xticklabels([name for name, _ in d_specs], fontsize=8.5)
            ax3.set_ylabel("Deeper Births Recovered (%, $N=54$)")
            ax3.set_ylim(0, 50)
            ax3.set_title("C. Uncapped Full Scan ($6$ seeds, $95\\text{–}99.8\\%$ cov)")
            ax3.grid(axis="y", alpha=0.25)

            ax3b = ax3.twinx()
            ax3b.plot(dx, over_96, "o--", color="#111111", linewidth=2, label="Cones $> k_{max}$ at $L=96$ (%)")
            ax3b.set_ylabel("Cones Exceeding $k_{max}=24$ at $L=96$ (%)")
            ax3b.set_ylim(0, 100)
            h5, l5 = ax3.get_legend_handles_labels()
            h6, l6 = ax3b.get_legend_handles_labels()
            ax3.legend(h5 + h6, l5 + l6, loc="upper right", fontsize=7.3, frameon=True)
        elif t_rows:
            ax3 = axes[2]
            base_c2 = [r for r in c_rows if r["label"] == "unit_coupled_c2"]
            p_specs = [
                ("c2_k1\n(static)", base_c2),
                ("c2_k1\n(rot r=6)", [r for r in t_rows if r["label"] == "coupled_c2_k1_r6"]),
                ("d3_k2\n(P=1)", [r for r in t_rows if r["label"] == "d3_k2_p1"]),
                ("c2_k2\n(static)", [r for r in t_rows if r["label"] == "coupled_c2_k2_r0"]),
                ("c2_k2\n(rot r=6)", [r for r in t_rows if r["label"] == "coupled_c2_k2_r6"]),
            ]
            px = np.arange(len(p_specs))
            p_cone_k = [float(np.mean([r["cone_median_max_k"] for r in rs])) for _, rs in p_specs]
            p_cone_rec = [100.0 * float(np.mean([r["cone_recovery_rate"] for r in rs])) for _, rs in p_specs]
            bar_colors = ["#2ca02c", "#d62728", "#9467bd", "#2ca02c", "#2ca02c"]

            ax3.bar(px, p_cone_rec, width=0.52, color=bar_colors, alpha=0.72, label="Cone cubic recovery (%)")
            for idx_p, val in enumerate(p_cone_rec):
                ax3.text(idx_p, val + 1.5, f"{val:.1f}%", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
            ax3.set_xticks(px)
            ax3.set_xticklabels([name for name, _ in p_specs], fontsize=8.5)
            ax3.set_ylabel("Deeper Births Recovered (%)")
            ax3.set_ylim(0, 52)
            ax3.set_title("C. Rotation: K=1 Trap vs. K=2 Split (Exp 4C)")
            ax3.grid(axis="y", alpha=0.25)

            ax3b = ax3.twinx()
            ax3b.plot(px, p_cone_k, "o-", color="#111111", linewidth=2, label="$k_{cone}$ (wires)")
            ax3b.set_ylabel("Median $k_{cone}$ (wires)")
            ax3b.set_ylim(12, 26)
            h5, l5 = ax3.get_legend_handles_labels()
            h6, l6 = ax3b.get_legend_handles_labels()
            ax3.legend(h5 + h6, l5 + l6, loc="upper right", fontsize=7.5, frameon=True)

        fig.tight_layout()
        p4 = results_dir / "fig4_local_window_vs_width.png"
        fig.savefig(p4)
        plt.close(fig)
        saved.append(p4)

    # --- Figure 5: Exp 5 Deterministic Cayley-Expander Mixing vs. Random Coupling ---
    exp5 = data.get("exp5_expander_defense")
    if exp5 and exp5.get("stride_L") and exp4 and exp4.get("full_coverage_stress"):
        fc_rows = exp4["full_coverage_stress"]
        e5a = exp5["stride_L"]
        e5b = exp5.get("stride_half_L", [])

        fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.4))

        # Panel A: Controlled ablation at stride = L (Random c=2 vs Expander e=2,3,4 & rot r=6)
        ax1 = axes[0]
        specs_a = [
            ("Random c=2\n(184x)", fc_rows, "unit_coupled_c2"),
            ("Expander e=2\n(184x)", e5a, "expander_e2_k1_r0"),
            ("Expander e=3\n(200x)", e5a, "expander_e3_k1_r0"),
            ("Expander e=4\n(216x)", e5a, "expander_e4_k1_r0"),
            ("Expander e=3\nrot r=6 (324x)", e5a, "expander_e3_k1_r6"),
        ]
        xa = np.arange(len(specs_a))
        w = 0.34
        rec44, rec96, over96 = [], [], []
        for _, src_rows, lbl in specs_a:
            s44 = [r for r in src_rows if r["label"] == lbl and r["window_len"] == 44]
            s96 = [r for r in src_rows if r["label"] == lbl and r["window_len"] == 96]
            rec44.append(100.0 * sum(r["cone_recovered_births"] for r in s44) / max(1, sum(r["deeper_births"] for r in s44)))
            rec96.append(100.0 * sum(r["cone_recovered_births"] for r in s96) / max(1, sum(r["deeper_births"] for r in s96)))
            over96.append(100.0 * float(np.mean([r["cone_exceeded_frac"] for r in s96])))

        b1 = ax1.bar(xa - w / 2, rec44, width=w, color="#1f77b4", alpha=0.82, label="L=44 recovery (%)")
        b2 = ax1.bar(xa + w / 2, rec96, width=w, color="#d62728", alpha=0.82, label="L=96 recovery (%)")
        for bars in (b1, b2):
            for bar in bars:
                h_val = bar.get_height()
                ax1.text(
                    bar.get_x() + bar.get_width() / 2,
                    h_val + 0.8,
                    f"{h_val:.1f}%",
                    ha="center",
                    va="bottom",
                    fontsize=7.2,
                    fontweight="bold",
                )
        ax1.set_xticks(xa)
        ax1.set_xticklabels([s[0] for s in specs_a], fontsize=7.8)
        ax1.set_ylabel("Deeper Births Recovered (%, 6 seeds, N=54)")
        ax1.set_ylim(0, 44)
        ax1.set_title("A. Random vs. Expander Mixing (stride = L)")
        ax1.grid(axis="y", alpha=0.25)

        ax1b = ax1.twinx()
        ax1b.plot(xa, over96, "s--", color="#111111", linewidth=1.8, markersize=5, label="Cones > k_max at L=96 (%)")
        ax1b.set_ylabel("Cones Exceeding $k_{max}=24$ at $L=96$ (%)")
        ax1b.set_ylim(60, 102)
        h1, l1 = ax1.get_legend_handles_labels()
        h2, l2 = ax1b.get_legend_handles_labels()
        ax1.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=7.2, frameon=True)

        # Panel B: Non-overlapping (stride = L) vs Overlapping (stride = L/2) worst-case recovery & min_k
        ax2 = axes[1]
        exp_labels = [
            ("e=2, r=0\n(184x)", "expander_e2_k1_r0"),
            ("e=3, r=0\n(200x)", "expander_e3_k1_r0"),
            ("e=4, r=0\n(216x)", "expander_e4_k1_r0"),
            ("e=3, r=6\n(324x)", "expander_e3_k1_r6"),
        ]
        xb = np.arange(len(exp_labels))
        best_nonov, best_ov, min_ks = [], [], []
        for _, lbl in exp_labels:
            # Peak recovery across L in {44, 96, 160}
            p_nonov = max(
                100.0
                * sum(r["cone_recovered_births"] for r in e5a if r["label"] == lbl and r["window_len"] == wl)
                / max(1, sum(r["deeper_births"] for r in e5a if r["label"] == lbl and r["window_len"] == wl))
                for wl in (44, 96, 160)
            )
            p_ov = (
                max(
                    100.0
                    * sum(r["cone_recovered_births"] for r in e5b if r["label"] == lbl and r["window_len"] == wl)
                    / max(1, sum(r["deeper_births"] for r in e5b if r["label"] == lbl and r["window_len"] == wl))
                    for wl in (44, 96, 160)
                )
                if e5b
                else 0.0
            )
            best_nonov.append(p_nonov)
            best_ov.append(p_ov)
            min_ks.append(min(int(r["cone_min_k"]) for r in (e5b or e5a) if r["label"] == lbl))

        b3 = ax2.bar(xb - w / 2, best_nonov, width=w, color="#ff7f0e", alpha=0.82, label="Peak recovery (stride = L)")
        b4 = ax2.bar(xb + w / 2, best_ov, width=w, color="#9467bd", alpha=0.85, label="Peak recovery (stride = L/2)")
        for bars in (b3, b4):
            for bar in bars:
                h_val = bar.get_height()
                ax2.text(
                    bar.get_x() + bar.get_width() / 2,
                    h_val + 0.8,
                    f"{h_val:.1f}%",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    fontweight="bold",
                )
        for idx_b, mk in enumerate(min_ks):
            ax2.text(
                idx_b,
                3.0,
                f"min k={mk}",
                ha="center",
                va="bottom",
                fontsize=7.5,
                color="#111111",
                bbox={"boxstyle": "round,pad=0.2", "facecolor": "#ffffff", "alpha": 0.88, "edgecolor": "#888888"},
            )
        ax2.set_xticks(xb)
        ax2.set_xticklabels([s[0] for s in exp_labels], fontsize=8.0)
        ax2.set_ylabel("Peak Adaptive-L Recovery Across L ∈ {44, 96, 160} (%)")
        ax2.set_ylim(0, 50)
        ax2.set_title("B. Overlapping Scan & Persistent min $k_{cone}$ Floor")
        ax2.grid(axis="y", alpha=0.25)
        ax2.legend(loc="upper right", fontsize=7.5, frameon=True)

        fig.tight_layout()
        p5 = results_dir / "fig5_expander_vs_random_cones.png"
        fig.savefig(p5)
        plt.close(fig)
        saved.append(p5)

    # ------------------------------------------------------------------
    # Figure 6: Experiment 6 — Additive t-Share Carrier Diffusion Ablation
    # ------------------------------------------------------------------
    exp6 = data.get("exp6_shared_carrier_defense")
    if exp6:
        e6_cone = exp6.get("strict_deg4_cone_stride_half_L", [])
        e6_pair = exp6.get("strict_deg4_pair_cone_stride_half_L", [])
        if e6_cone and e6_pair:
            fig, axes = plt.subplots(1, 2, figsize=(11.6, 4.3))

            # Panel A: Strict deg>=4 (N=33) peak & L=44/L=96 recovery under overlapping cone (stride=L/2)
            ax1 = axes[0]
            cone_specs = [
                ("Random\nc=2, K=1\n(184x)", "unit_coupled_c2"),
                ("Random\nK=2, r=6\n(685x)", "coupled_c2_k2_r6"),
                ("Expander\ne=3, t=1\n(200x)", "expander_e3_k1_r0"),
                ("Shared\nt=2, sr=0\n(347x)", "shared_t2_e3_sr0"),
                ("Shared\nt=2, sr=1\n(419x)", "shared_t2_e3_sr1"),
                ("Shared\nt=2, sr=2\n(491x)", "shared_t2_e3_sr2"),
            ]
            xa = np.arange(len(cone_specs))
            w = 0.36
            rec44, rec96 = [], []
            for _, lbl in cone_specs:
                s44 = [r for r in e6_cone if r["label"] == lbl and r["window_len"] == 44]
                s96 = [r for r in e6_cone if r["label"] == lbl and r["window_len"] == 96]
                rec44.append(
                    100.0
                    * sum(r["cone_recovered_births"] for r in s44)
                    / max(1, sum(r["deeper_births"] for r in s44))
                )
                rec96.append(
                    100.0
                    * sum(r["cone_recovered_births"] for r in s96)
                    / max(1, sum(r["deeper_births"] for r in s96))
                )

            b1 = ax1.bar(xa - w / 2, rec44, width=w, color="#1f77b4", alpha=0.85, label="L=44 cone (stride=22)")
            b2 = ax1.bar(xa + w / 2, rec96, width=w, color="#d62728", alpha=0.85, label="L=96 cone (stride=48)")
            for bars in (b1, b2):
                for bar in bars:
                    h_val = bar.get_height()
                    ax1.text(
                        bar.get_x() + bar.get_width() / 2,
                        h_val + 0.6,
                        f"{h_val:.1f}%",
                        ha="center",
                        va="bottom",
                        fontsize=6.8,
                        fontweight="bold",
                    )
            ax1.set_xticks(xa)
            ax1.set_xticklabels([s[0] for s in cone_specs], fontsize=7.4)
            ax1.set_ylabel("Strict deg ≥ 4 Births Recovered (%, N=33)")
            ax1.set_ylim(0, 34)
            ax1.set_title("A. Overlapping Cone Attack (stride = L/2, strict deg ≥ 4)")
            ax1.grid(axis="y", alpha=0.25)
            ax1.legend(loc="upper right", fontsize=7.4, frameon=True)

            # Panel B: Adaptive Pair-Merged Cone Attack (L=96 & L=160, stride=L/2)
            ax2 = axes[1]
            pair_specs = [
                ("Expander\ne=3, t=1\n(200x)", "expander_e3_k1_r0"),
                ("Shared\nt=2, sr=0\n(347x)", "shared_t2_e3_sr0"),
                ("Shared\nt=2, sr=1\n(419x)", "shared_t2_e3_sr1"),
                ("Shared\nt=2, sr=2\n(491x)", "shared_t2_e3_sr2"),
            ]
            xb = np.arange(len(pair_specs))
            p96, p160 = [], []
            for _, lbl in pair_specs:
                s96 = [r for r in e6_pair if r["label"] == lbl and r["window_len"] == 96]
                s160 = [r for r in e6_pair if r["label"] == lbl and r["window_len"] == 160]
                p96.append(
                    100.0
                    * sum(r["cone_recovered_births"] for r in s96)
                    / max(1, sum(r["deeper_births"] for r in s96))
                )
                p160.append(
                    100.0
                    * sum(r["cone_recovered_births"] for r in s160)
                    / max(1, sum(r["deeper_births"] for r in s160))
                )

            b3 = ax2.bar(xb - w / 2, p96, width=w, color="#9467bd", alpha=0.86, label="L=96 pair_cone (stride=48)")
            b4 = ax2.bar(xb + w / 2, p160, width=w, color="#2ca02c", alpha=0.86, label="L=160 pair_cone (stride=80)")
            for bars in (b3, b4):
                for bar in bars:
                    h_val = bar.get_height()
                    ax2.text(
                        bar.get_x() + bar.get_width() / 2,
                        h_val + 0.5,
                        f"{h_val:.1f}%",
                        ha="center",
                        va="bottom",
                        fontsize=7.3,
                        fontweight="bold",
                    )
            ax2.set_xticks(xb)
            ax2.set_xticklabels([s[0] for s in pair_specs], fontsize=8.0)
            ax2.set_ylabel("Strict deg ≥ 4 Births Recovered (%, N=33)")
            ax2.set_ylim(0, 24)
            ax2.set_title("B. Adaptive Pair-Merged Cone Attack (stride = L/2)")
            ax2.grid(axis="y", alpha=0.25)
            ax2.legend(loc="upper right", fontsize=7.5, frameon=True)

            fig.tight_layout()
            p6 = results_dir / "fig6_shared_carrier_ablation.png"
            fig.savefig(p6)
            plt.close(fig)
            saved.append(p6)

    return saved
