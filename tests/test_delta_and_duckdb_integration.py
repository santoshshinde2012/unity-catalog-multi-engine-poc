"""Integration test verifying DeltaRsTableWriter + DuckDB delta scan + DeltaRsEngine."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import duckdb

from uc_multi_engine.data.generator import DeterministicLibraryLoanGenerator
from uc_multi_engine.data.writer import DeltaRsTableWriter
from uc_multi_engine.domain.models import TableMetadata
from uc_multi_engine.engines.deltars_engine import DeltaRsEngine


class _StaticTableCatalog:
    def __init__(self, location: str) -> None:
        self._location = location

    def ensure_catalog(self, catalog_name: str, comment: str = "") -> None:
        _ = (catalog_name, comment)

    def ensure_schema(self, catalog_name: str, schema_name: str, comment: str = "") -> None:
        _ = (catalog_name, schema_name, comment)

    def register_external_delta_table(
        self,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        storage_location: str,
        columns: Sequence[dict[str, object]],
        comment: str = "",
    ) -> TableMetadata:
        _ = (columns, comment)
        return TableMetadata(
            catalog_name, schema_name, table_name, storage_location, "DELTA", "EXTERNAL"
        )

    def get_table(self, full_name: str, token: str | None = None) -> TableMetadata:
        _ = (full_name, token)
        return TableMetadata(
            "library", "circulation", "library_loans", self._location, "DELTA", "EXTERNAL"
        )

    def probe_table_access(self, full_name: str, token: str) -> tuple[int, str]:
        _ = (full_name, token)
        return 200, "{}"


def test_delta_table_round_trip_matches_between_duckdb_and_deltars(tmp_path: Path) -> None:
    loans = DeterministicLibraryLoanGenerator(seed=42).generate(200)
    delta_dir = DeltaRsTableWriter().write(loans, tmp_path / "library_loans")

    # Verify via DeltaRsEngine
    deltars_engine = DeltaRsEngine(catalog_client=_StaticTableCatalog(delta_dir.as_uri()))
    deltars_result = deltars_engine.query_library_loans(
        endpoint="http://unused",
        catalog_name="library",
        schema_name="circulation",
        table_name="library_loans",
        token="",
    )

    # Verify directly via DuckDB delta_scan on the exact same Delta table
    con = duckdb.connect(":memory:")
    try:
        con.execute("LOAD delta;")
        row = con.execute(
            f"""
            SELECT
                COUNT(*)::BIGINT,
                SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END)::BIGINT,
                SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END)::BIGINT,
                SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END)::BIGINT
            FROM delta_scan('{delta_dir.as_posix()}')
            """
        ).fetchone()
    finally:
        con.close()

    assert row is not None
    assert deltars_result.total_loans == int(row[0]) == 200
    assert deltars_result.active_loans == int(row[1])
    assert deltars_result.overdue_loans == int(row[2])
    assert deltars_result.returned_loans == int(row[3])
    assert (
        deltars_result.active_loans + deltars_result.overdue_loans + deltars_result.returned_loans
        == 200
    )
