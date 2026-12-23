from __future__ import annotations

from pathlib import Path

from uc_multi_engine.data.generator import DeterministicLibraryLoanGenerator
from uc_multi_engine.data.writer import DeltaRsTableWriter
from uc_multi_engine.experiments.deep_verification import (
    DmlSchemaParityExperiment,
    RbacMatrixEntry,
    RbacMatrixResult,
    append_evolved_loans_with_late_fee,
)


def test_delta_schema_evolution_append_and_duckdb_deltars_parity(tmp_path: Path) -> None:
    table_path = tmp_path / "library_loans"
    loans = DeterministicLibraryLoanGenerator().generate(200)
    DeltaRsTableWriter().write(loans, table_path)

    version = append_evolved_loans_with_late_fee(table_path, start_loan_id=201, count=50)
    assert version == 1

    dk = DmlSchemaParityExperiment._check_duckdb_evolved(table_path)
    dr = DmlSchemaParityExperiment._check_deltars_evolved(table_path)

    assert dk.total_loans == dr.total_loans == 250
    assert dk.has_late_fee_column is True and dr.has_late_fee_column is True
    assert dk.null_late_fee_rows == dr.null_late_fee_rows == 200
    assert dk.populated_late_fee_rows == dr.populated_late_fee_rows == 50
    assert dk.total_late_fee_usd == dr.total_late_fee_usd == 25.0


def test_rbac_matrix_result_invariants() -> None:
    entries = [
        RbacMatrixEntry("admin", "metastore_admin", True, 200, True, True, True, 200, 200, True),
        RbacMatrixEntry(
            "analyst@library.local",
            "analyst_granted_select",
            True,
            200,
            True,
            True,
            True,
            200,
            200,
            True,
        ),
        RbacMatrixEntry(
            "analyst@library.local",
            "analyst_revoked_select",
            False,
            403,
            False,
            False,
            False,
            None,
            None,
            True,
        ),
        RbacMatrixEntry(
            "viewer@external.local",
            "viewer_unauthorized",
            False,
            403,
            False,
            False,
            False,
            None,
            None,
            True,
        ),
    ]
    res = RbacMatrixResult(entries=entries, all_matched=all(e.matches_expectation for e in entries))
    assert res.all_matched is True
    assert len(res.entries) == 4


def test_discover_uc_home_prefers_explicit_and_env(tmp_path: Path, monkeypatch) -> None:
    from uc_multi_engine.e2e import UcEndToEndSummary, discover_uc_home

    fake_uc = tmp_path / "unitycatalog-local"
    (fake_uc / "server").mkdir(parents=True)
    assert discover_uc_home(fake_uc) == fake_uc

    monkeypatch.setenv("UC_HOME", str(fake_uc))
    assert discover_uc_home(None) == fake_uc

    summary = UcEndToEndSummary(
        core_engines_agreed=True,
        core_engine_count=3,
        core_access_revocation_passed=True,
        rbac_cells_matched=12,
        rbac_cells_total=12,
        dml_schema_evolution_passed=True,
        dml_total_rows=250,
        dml_delta_version=1,
        all_passed=True,
        elapsed_seconds=12.5,
        deep_verification_path="output/deep_verification.json",
    )
    rendered = summary.format_report()
    assert "[PASS]" in rendered
    assert "12/12" in rendered
