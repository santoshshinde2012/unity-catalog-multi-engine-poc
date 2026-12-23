#!/usr/bin/env python3
"""Single-command end-to-end runner for Unity Catalog OSS Multi-Engine POC."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from uc_multi_engine.e2e import (
    UcEndToEndOrchestrator,
    discover_java_home,
    discover_uc_home,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run full Unity Catalog OSS E2E workflow: server lifecycle, "
            "3-engine parity, 4-principal RBAC matrix, and Delta schema evolution."
        )
    )
    parser.add_argument("--uc-home", type=Path, default=None, help="Path to local UC OSS build.")
    parser.add_argument("--java-home", type=Path, default=None, help="Explicit JAVA_HOME path.")
    parser.add_argument("--work-dir", type=Path, default=Path("uc-data"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--deep-port", type=int, default=18088)
    parser.add_argument("--rows", type=int, default=200)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    uc_home = discover_uc_home(args.uc_home)
    if uc_home is None:
        print(
            "ERROR: Local Unity Catalog OSS installation not found.\n"
            "Set UC_HOME=/path/to/unitycatalog, pass --uc-home, or run "
            "'scripts/bootstrap_uc.sh' to build it locally.",
            file=sys.stderr,
        )
        return 2

    java_home = discover_java_home(args.java_home)
    orchestrator = UcEndToEndOrchestrator(
        uc_home=uc_home,
        work_dir=args.work_dir,
        output_dir=args.output_dir,
        port=args.port,
        deep_port=args.deep_port,
        java_home=java_home,
        rows=args.rows,
    )
    summary = orchestrator.run(summary_out=args.output_dir / "e2e_summary.json")
    print(summary.format_report())
    return 0 if summary.all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
