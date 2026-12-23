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
        RbacMatrixEntry("analyst@library.local", "analyst_granted_select", True, 200, True, True, True, 200, 200, True),
        RbacMatrixEntry("analyst@library.local", "analyst_revoked_select", False, 403, False, False, False, None, None, True),
        RbacMatrixEntry("viewer@external.local", "viewer_unauthorized", False, 403, False, False, False, None, None, True),
    ]
    res = RbacMatrixResult(entries=entries, all_matched=all(e.matches_expectation for e in entries))
    assert res.all_matched is True
    assert len(res.entries) == 4
