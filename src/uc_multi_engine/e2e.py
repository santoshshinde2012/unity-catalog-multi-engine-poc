"""Zero-friction end-to-end orchestrator for Unity Catalog OSS Multi-Engine POC."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from uc_multi_engine.catalog.server import LocalUCServerManager
from uc_multi_engine.container import build_orchestrator
from uc_multi_engine.domain.models import CatalogConfig
from uc_multi_engine.experiments.deep_verification import UcDeepExperimentSuite


def discover_uc_home(explicit: Path | None = None) -> Path | None:
    """Auto-detect a local Unity Catalog OSS installation directory."""
    if explicit is not None:
        return explicit if explicit.exists() else None

    env_home = os.environ.get("UC_HOME")
    if env_home:
        candidate = Path(env_home).expanduser()
        if candidate.exists():
            return candidate

    search_roots = [Path.home() / "opt", Path("/opt"), Path.cwd()]
    for root in search_roots:
        if not root.exists():
            continue
        for match in sorted(root.glob("unitycatalog*"), reverse=True):
            if match.is_dir() and (match / "server").exists():
                return match
    return None


def discover_java_home(explicit: Path | None = None) -> Path | None:
    """Auto-detect a local Java 17+ installation directory."""
    if explicit is not None:
        return explicit if explicit.exists() else None

    env_java = os.environ.get("JAVA_HOME")
    if env_java:
        candidate = Path(env_java).expanduser()
        if (candidate / "bin" / "java").exists():
            return candidate

    home_java = Path.home() / "opt" / "java"
    if (home_java / "bin" / "java").exists():
        return home_java
    return None


@dataclass(frozen=True)
class UcEndToEndSummary:
    """Consolidated end-to-end verification summary across parity, RBAC, and DML."""

    core_engines_agreed: bool
    core_engine_count: int
    core_access_revocation_passed: bool
    rbac_cells_matched: int
    rbac_cells_total: int
    dml_schema_evolution_passed: bool
    dml_total_rows: int
    dml_delta_version: int
    all_passed: bool
    elapsed_seconds: float
    deep_verification_path: str

    def format_report(self) -> str:
        """Render a concise human-readable end-to-end summary."""
        status = "PASS" if self.all_passed else "FAIL"
        lines = [
            "================================================================",
            f"Unity Catalog OSS Multi-Engine — End-to-End Summary [{status}]",
            "================================================================",
            f"  Core 3-engine parity : {'PASS' if self.core_engines_agreed else 'FAIL'} "
            f"({self.core_engine_count} engines agreed)",
            f"  Core revoke 403 check: {'PASS' if self.core_access_revocation_passed else 'FAIL'}",
            f"  Casbin RBAC matrix   : {self.rbac_cells_matched}/{self.rbac_cells_total} "
            f"principal/engine cells matched",
            f"  Delta schema parity  : {'PASS' if self.dml_schema_evolution_passed else 'FAIL'} "
            f"({self.dml_total_rows} rows, Delta v{self.dml_delta_version}, late_fee_usd)",
            f"  Elapsed time         : {self.elapsed_seconds:.2f}s",
            f"  Deep verification    : {self.deep_verification_path}",
            "================================================================",
        ]
        return "\n".join(lines)


class UcEndToEndOrchestrator:
    """Runs core 3-engine parity + RBAC matrix + Delta schema evolution with clean teardown."""

    def __init__(
        self,
        uc_home: Path,
        work_dir: Path,
        output_dir: Path,
        port: int = 18080,
        deep_port: int = 18088,
        java_home: Path | None = None,
        rows: int = 200,
    ) -> None:
        self._uc_home = uc_home
        self._work_dir = work_dir
        self._output_dir = output_dir
        self._port = port
        self._deep_port = deep_port
        self._java_home = java_home
        self._rows = rows

    def run(self, summary_out: Path | None = None) -> UcEndToEndSummary:
        """Execute full UC OSS lifecycle, verify all invariants, and stop all Java servers."""
        started = time.perf_counter()
        self._output_dir.mkdir(parents=True, exist_ok=True)
        deep_json = self._output_dir / "deep_verification.json"

        # Stage 1: Core 3-engine parity + access revocation check
        with LocalUCServerManager(
            uc_home=self._uc_home,
            work_dir=self._work_dir / "core-uc-server",
            port=self._port,
            enable_authorization=True,
            java_home=self._java_home,
        ) as server:
            config = CatalogConfig(endpoint=server.endpoint, admin_token=server.admin_token)
            orchestrator = build_orchestrator(
                config,
                private_key_path=server.private_key_path,
                java_home=self._java_home,
                include_spark=True,
            )
            core_summary = orchestrator.run(
                config=config,
                table_path=self._work_dir / "core-data" / "library_loans",
                loan_count=self._rows,
                verify_access=True,
            )

        # Stage 2: 4-principal Casbin RBAC matrix + Delta late_fee_usd schema evolution parity
        deep_report = UcDeepExperimentSuite(
            uc_home=self._uc_home,
            work_dir=self._work_dir / "deep-experiments",
            port=self._deep_port,
            java_home=self._java_home,
        ).run_all(json_out=deep_json)

        rbac_entries = deep_report.rbac_matrix.entries
        rbac_matched = sum(
            int(e.rest_allowed == e.expected_allowed)
            + int(e.duckdb_allowed == e.expected_allowed)
            + int(e.spark_allowed == e.expected_allowed)
            for e in rbac_entries
        )
        rbac_total = len(rbac_entries) * 3

        core_ok = core_summary.agreement.all_match
        revoke_ok = core_summary.access_check is not None and core_summary.access_check.passed
        rbac_ok = deep_report.rbac_matrix.all_matched and rbac_matched == rbac_total
        dml_ok = deep_report.dml_schema_parity.all_engines_schema_and_sum_match
        all_passed = core_ok and revoke_ok and rbac_ok and dml_ok

        summary = UcEndToEndSummary(
            core_engines_agreed=core_ok,
            core_engine_count=1 + len(core_summary.agreement.compared_engines),
            core_access_revocation_passed=revoke_ok,
            rbac_cells_matched=rbac_matched,
            rbac_cells_total=rbac_total,
            dml_schema_evolution_passed=dml_ok,
            dml_total_rows=deep_report.dml_schema_parity.expected_total_rows,
            dml_delta_version=deep_report.dml_schema_parity.delta_version_after_dml,
            all_passed=all_passed,
            elapsed_seconds=round(time.perf_counter() - started, 2),
            deep_verification_path=str(deep_json),
        )

        if summary_out is not None:
            summary_out.parent.mkdir(parents=True, exist_ok=True)
            summary_out.write_text(json.dumps(asdict(summary), indent=2) + "\n", encoding="utf-8")
        return summary
