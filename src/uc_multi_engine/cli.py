"""Command-line entrypoint for the Unity Catalog OSS multi-engine POC."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from importlib import metadata
from pathlib import Path

from uc_multi_engine.catalog.server import LocalUCServerManager
from uc_multi_engine.container import build_orchestrator
from uc_multi_engine.domain.models import CatalogConfig, PocRunSummary
from uc_multi_engine.e2e import discover_uc_home


def _resolve_java_home(explicit: str | None) -> Path | None:
    if explicit:
        return Path(explicit)
    env_java = os.environ.get("JAVA_HOME")
    if env_java:
        return Path(env_java)
    default_jdk = Path.home() / "opt" / "java"
    if default_jdk.exists():
        return default_jdk
    return None


_ENGINE_PACKAGES = {
    "DuckDB": "duckdb",
    "PySpark": "pyspark",
    "Delta-RS (UC REST)": "deltalake",
}


def _display_storage(location: str) -> str:
    """Show a repo-relative storage location so output never leaks machine paths."""
    raw = location.removeprefix("file://")
    try:
        return str(Path(raw).resolve().relative_to(Path.cwd()))
    except ValueError:
        return Path(raw).name


def _engine_label(engine_name: str) -> str:
    """Append the installed package version to an engine name when known."""
    package = _ENGINE_PACKAGES.get(engine_name)
    if package is None:
        return engine_name
    try:
        return f"{engine_name} {metadata.version(package)}"
    except metadata.PackageNotFoundError:
        return engine_name


def _print_summary(summary: PocRunSummary) -> None:
    print("=" * 78)
    print("Unity Catalog OSS: One Table, Multi-Engine POC")
    print("=" * 78)
    print(f"Table:            {summary.table.full_name}")
    print(f"Format / Type:    {summary.table.data_source_format} ({summary.table.table_type})")
    print(f"Storage Location: {_display_storage(summary.table.storage_location)}")
    print(f"Rows Written:     {summary.row_count_written}")
    print("-" * 78)
    print(
        f"{'Engine':<28} {'Total':>7} {'Active':>8} {'Overdue':>9} "
        f"{'Returned':>10} {'Time (ms)':>10}"
    )
    print("-" * 78)
    for res in summary.engine_results:
        print(
            f"{_engine_label(res.engine_name):<28} {res.total_loans:>7} {res.active_loans:>8} "
            f"{res.overdue_loans:>9} {res.returned_loans:>10} {res.elapsed_ms:>10.2f}"
        )
    print("-" * 78)

    baseline = summary.engine_results[0]
    print("Branch Breakdown (identical across all engines):")
    for b in baseline.branch_summaries:
        print(
            f"  - {b.branch:<18} total={b.total_loans:>3}  active={b.active_loans:>2}  "
            f"overdue={b.overdue_loans:>2}  returned={b.returned_loans:>3}"
        )
    print("Genre Breakdown (identical across all engines):")
    for g in baseline.genre_summaries:
        print(f"  - {g.genre:<18} total={g.total_loans:>3}  overdue={g.overdue_loans:>2}")

    print("-" * 78)
    status_label = "PASS (100% identical)" if summary.agreement.all_match else "FAIL"
    print(f"Cross-Engine Agreement: {status_label}")
    for diff in summary.agreement.discrepancies:
        print(f"  DISCREPANCY: {diff}")

    if summary.access_check is not None:
        ac = summary.access_check
        ac_status = "PASS" if ac.passed else "FAIL"
        print("-" * 78)
        print(f"Access Control & Revocation ({ac.principal}): {ac_status}")
        print(
            f"  - With SELECT granted:    read_succeeded={ac.granted_read_succeeded} "
            f"(rows={ac.granted_row_count})"
        )
        print(
            f"  - After SELECT revoked:   rest_http={ac.revoked_rest_status_code} "
            f"(denied={ac.revoked_rest_denied}), engine_denied={ac.revoked_engine_denied}"
        )
        if ac.revoked_engine_error:
            print(f"  - Engine error excerpt:   {ac.revoked_engine_error}")
    print("=" * 78)


def _write_json_report(summary: PocRunSummary, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = asdict(summary)
    if summary.access_check is not None:
        payload["access_check"]["passed"] = summary.access_check.passed
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="uc-poc",
        description="Run the Unity Catalog OSS One Table, Multi-Engine POC.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Execute the end-to-end multi-engine POC.")
    run_cmd.add_argument(
        "--endpoint",
        default=None,
        help="Existing Unity Catalog OSS endpoint (e.g., http://127.0.0.1:8080).",
    )
    run_cmd.add_argument(
        "--token",
        default="",
        help="Admin bearer token when using --endpoint with authorization enabled.",
    )
    run_cmd.add_argument(
        "--private-key",
        default=None,
        help="Path to UC signing private key PEM (enables live access-revocation check).",
    )
    run_cmd.add_argument(
        "--uc-home",
        default=None,
        help="Path to a local Unity Catalog OSS build to boot an isolated managed server.",
    )
    run_cmd.add_argument(
        "--port",
        type=int,
        default=18080,
        help="Port for the managed local Unity Catalog OSS server (default: 18080).",
    )
    run_cmd.add_argument(
        "--java-home",
        default=None,
        help="Explicit JAVA_HOME path for PySpark and managed UC server.",
    )
    run_cmd.add_argument(
        "--table-path",
        default="data/library_loans",
        help="Local directory for the Delta Lake table (default: data/library_loans).",
    )
    run_cmd.add_argument(
        "--rows",
        type=int,
        default=200,
        help="Number of synthetic library loan rows to generate (default: 200).",
    )
    run_cmd.add_argument(
        "--skip-spark",
        action="store_true",
        help="Skip PySpark and run DuckDB + Delta-RS only.",
    )
    run_cmd.add_argument(
        "--skip-access-check",
        action="store_true",
        help="Skip the grant/revoke access-control verification.",
    )
    run_cmd.add_argument(
        "--output-json",
        default="output/run-summary.json",
        help="Path to save the JSON run summary (default: output/run-summary.json).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning a POSIX exit code."""
    args = build_parser().parse_args(argv)
    java_home = _resolve_java_home(args.java_home)

    if args.command != "run":
        return 1

    managed_uc_home = Path(args.uc_home) if args.uc_home else None
    if managed_uc_home is None and not args.endpoint:
        managed_uc_home = discover_uc_home()

    if managed_uc_home is not None:
        uc_home = managed_uc_home
        work_dir = Path("uc-data")
        with LocalUCServerManager(
            uc_home=uc_home,
            work_dir=work_dir,
            port=args.port,
            enable_authorization=not args.skip_access_check,
            java_home=java_home,
        ) as server:
            config = CatalogConfig(
                endpoint=server.endpoint,
                admin_token=server.admin_token,
            )
            orchestrator = build_orchestrator(
                config,
                private_key_path=server.private_key_path,
                java_home=java_home,
                include_spark=not args.skip_spark,
            )
            summary = orchestrator.run(
                config=config,
                table_path=Path(args.table_path),
                loan_count=args.rows,
                verify_access=not args.skip_access_check,
            )
    else:
        endpoint = args.endpoint or "http://127.0.0.1:8080"
        config = CatalogConfig(endpoint=endpoint, admin_token=args.token)
        orchestrator = build_orchestrator(
            config,
            private_key_path=Path(args.private_key) if args.private_key else None,
            java_home=java_home,
            include_spark=not args.skip_spark,
        )
        summary = orchestrator.run(
            config=config,
            table_path=Path(args.table_path),
            loan_count=args.rows,
            verify_access=not args.skip_access_check,
        )

    _print_summary(summary)
    if args.output_json:
        _write_json_report(summary, Path(args.output_json))

    if not summary.agreement.all_match:
        return 2
    if summary.access_check is not None and not summary.access_check.passed:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
