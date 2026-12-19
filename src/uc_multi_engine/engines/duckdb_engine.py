"""DuckDB query engine backed by the Unity Catalog and Delta extensions."""

from __future__ import annotations

import time

import duckdb

from uc_multi_engine.domain.models import (
    BranchSummary,
    EngineQueryResult,
    GenreSummary,
)


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


class DuckDBEngine:
    """Queries a Unity Catalog Delta table via DuckDB's uc_catalog extension."""

    @property
    def name(self) -> str:
        """Engine identifier."""
        return "DuckDB"

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        """Attach the live Unity Catalog server in DuckDB and compute loan aggregates."""
        start = time.perf_counter()
        full_name = f"{catalog_name}.{schema_name}.{table_name}"
        con = duckdb.connect(":memory:")
        try:
            con.execute("INSTALL uc_catalog; LOAD uc_catalog;")
            con.execute("INSTALL delta; LOAD delta;")

            effective_token = token or "not-used"
            con.execute(
                f"""
                CREATE SECRET (
                    TYPE UC,
                    TOKEN '{_escape_sql_literal(effective_token)}',
                    ENDPOINT '{_escape_sql_literal(endpoint.rstrip("/"))}',
                    AWS_REGION 'us-east-2'
                );
                """
            )
            con.execute(
                f"ATTACH '{_escape_sql_literal(catalog_name)}' AS {catalog_name} (TYPE UC_CATALOG);"
            )

            totals_row = con.execute(
                f"""
                SELECT
                    COUNT(*)::BIGINT AS total_loans,
                    SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END)::BIGINT AS active_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END)::BIGINT AS overdue_loans,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END)::BIGINT AS returned_loans
                FROM {full_name}
                """
            ).fetchone()
            if totals_row is None:
                raise RuntimeError(f"DuckDB returned no aggregate row for {full_name}")

            branch_rows = con.execute(
                f"""
                SELECT
                    branch,
                    COUNT(*)::BIGINT AS total_loans,
                    SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END)::BIGINT AS active_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END)::BIGINT AS overdue_loans,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END)::BIGINT AS returned_loans
                FROM {full_name}
                GROUP BY branch
                ORDER BY branch ASC
                """
            ).fetchall()

            genre_rows = con.execute(
                f"""
                SELECT
                    genre,
                    COUNT(*)::BIGINT AS total_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END)::BIGINT AS overdue_loans
                FROM {full_name}
                GROUP BY genre
                ORDER BY genre ASC
                """
            ).fetchall()

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return EngineQueryResult(
                engine_name=self.name,
                table_full_name=full_name,
                total_loans=int(totals_row[0]),
                active_loans=int(totals_row[1]),
                overdue_loans=int(totals_row[2]),
                returned_loans=int(totals_row[3]),
                branch_summaries=tuple(
                    BranchSummary(
                        branch=str(r[0]),
                        total_loans=int(r[1]),
                        active_loans=int(r[2]),
                        overdue_loans=int(r[3]),
                        returned_loans=int(r[4]),
                    )
                    for r in branch_rows
                ),
                genre_summaries=tuple(
                    GenreSummary(
                        genre=str(r[0]),
                        total_loans=int(r[1]),
                        overdue_loans=int(r[2]),
                    )
                    for r in genre_rows
                ),
                elapsed_ms=round(elapsed_ms, 2),
            )
        finally:
            con.close()
