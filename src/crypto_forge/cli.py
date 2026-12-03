"""Command-line interface for Crypto Forge."""

from __future__ import annotations

import argparse
from pathlib import Path

from crypto_forge.benchmark import run_all_benchmarks
from crypto_forge.plots import generate_plots


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="crypto-forge",
        description="Empirical cryptanalysis and width-scaling harness for reversible-circuit obfuscation",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bench = sub.add_parser("bench", help="Run benchmark sweeps and save JSON/CSV")
    p_bench.add_argument("--out", type=Path, default=Path("results"))
    p_bench.add_argument(
        "--fast",
        action="store_true",
        help="Run only Experiments 1-3 (~50s); omit for full Experiments 1-4C (~9-10 min)",
    )

    p_plot = sub.add_parser("plot", help="Generate matplotlib figures from results/benchmarks.json")
    p_plot.add_argument("--out", type=Path, default=Path("results"))

    p_all = sub.add_parser("all", help="Run benchmarks and generate plots")
    p_all.add_argument("--out", type=Path, default=Path("results"))
    p_all.add_argument(
        "--fast",
        action="store_true",
        help="Run only Experiments 1-3 (~50s); omit for full Experiments 1-4C (~9-10 min)",
    )

    args = parser.parse_args()
    if args.cmd == "bench":
        run_all_benchmarks(args.out, include_exp4=not args.fast)
    elif args.cmd == "plot":
        paths = generate_plots(args.out)
        for p in paths:
            print(f"Wrote {p}")
    elif args.cmd == "all":
        run_all_benchmarks(args.out, include_exp4=not args.fast)
        paths = generate_plots(args.out)
        for p in paths:
            print(f"Wrote {p}")


if __name__ == "__main__":
    main()
