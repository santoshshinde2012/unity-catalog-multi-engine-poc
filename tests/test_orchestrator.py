"""Tests for MultiEnginePocOrchestrator demonstrating OCP and DIP."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from uc_multi_engine.data.generator import DeterministicLibraryLoanGenerator
from uc_multi_engine.domain.models import (
    BranchSummary,
    CatalogConfig,
    EngineQueryResult,
    GenreSummary,
    LibraryLoan,
    TableMetadata,
)
from uc_multi_engine.orchestrator import MultiEnginePocOrchestrator
from uc_multi_engine.verification.comparator import CrossEngineResultComparator


class _InMemoryWriter:
    def __init__(self) -> None:
        self.written: list[LibraryLoan] = []

    def write(self, loans: Sequence[LibraryLoan], destination: Path) -> Path:
        self.written = list(loans)
        return destination.resolve()


class _InMemoryCatalog:
    def __init__(self) -> None:
        self.registered: TableMetadata | None = None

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
        self.registered = TableMetadata(
            catalog_name, schema_name, table_name, storage_location, "DELTA", "EXTERNAL"
        )
        return self.registered

    def get_table(self, full_name: str, token: str | None = None) -> TableMetadata:
        _ = (full_name, token)
        assert self.registered is not None
        return self.registered

    def probe_table_access(self, full_name: str, token: str) -> tuple[int, str]:
        _ = (full_name, token)
        return 200, "{}"


class _StubEngine:
    def __init__(self, engine_name: str, total: int = 50) -> None:
        self._name = engine_name
        self._total = total

    @property
    def name(self) -> str:
        return self._name

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        _ = (endpoint, token)
        return EngineQueryResult(
            engine_name=self._name,
            table_full_name=f"{catalog_name}.{schema_name}.{table_name}",
            total_loans=self._total,
            active_loans=10,
            overdue_loans=10,
            returned_loans=30,
            branch_summaries=(BranchSummary("Central Library", self._total, 10, 10, 30),),
            genre_summaries=(GenreSummary("Technology", self._total, 10),),
            elapsed_ms=0.5,
        )


def test_orchestrator_runs_any_number_of_engines_without_modification(tmp_path: Path) -> None:
    writer = _InMemoryWriter()
    catalog = _InMemoryCatalog()
    orchestrator = MultiEnginePocOrchestrator(
        loan_generator=DeterministicLibraryLoanGenerator(seed=7),
        table_writer=writer,
        catalog_client=catalog,
        engines=[_StubEngine("EngineA"), _StubEngine("EngineB"), _StubEngine("EngineC")],
        comparator=CrossEngineResultComparator(),
    )

    summary = orchestrator.run(
        config=CatalogConfig(endpoint="http://127.0.0.1:18080"),
        table_path=tmp_path / "library_loans",
        loan_count=50,
        verify_access=False,
    )

    assert summary.row_count_written == 50
    assert len(writer.written) == 50
    assert len(summary.engine_results) == 3
    assert summary.agreement.all_match is True
    assert summary.table.full_name == "library.circulation.library_loans"
