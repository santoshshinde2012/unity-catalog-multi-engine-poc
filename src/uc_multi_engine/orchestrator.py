"""High-level POC orchestrator depending strictly on abstract protocols (DIP)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from uc_multi_engine.data.generator import LIBRARY_LOANS_UC_COLUMNS
from uc_multi_engine.domain.models import CatalogConfig, PocRunSummary
from uc_multi_engine.domain.protocols import (
    DeltaTableWriter,
    LoanGenerator,
    QueryEngine,
    ResultComparator,
    TableCatalogClient,
)
from uc_multi_engine.verification.access_verifier import AccessRevocationVerifier


class MultiEnginePocOrchestrator:
    """Coordinates table creation, Unity Catalog registration, queries, and checks."""

    def __init__(
        self,
        loan_generator: LoanGenerator,
        table_writer: DeltaTableWriter,
        catalog_client: TableCatalogClient,
        engines: Sequence[QueryEngine],
        comparator: ResultComparator,
        access_verifier: AccessRevocationVerifier | None = None,
    ) -> None:
        self._loan_generator = loan_generator
        self._table_writer = table_writer
        self._catalog_client = catalog_client
        self._engines = tuple(engines)
        self._comparator = comparator
        self._access_verifier = access_verifier

    def run(
        self,
        config: CatalogConfig,
        table_path: Path,
        loan_count: int = 200,
        verify_access: bool = True,
    ) -> PocRunSummary:
        """Execute the full end-to-end Unity Catalog multi-engine workflow."""
        loans = self._loan_generator.generate(loan_count)
        written_path = self._table_writer.write(loans, table_path)

        self._catalog_client.ensure_catalog(
            config.catalog_name,
            comment="Shared library catalog governed by Unity Catalog OSS.",
        )
        self._catalog_client.ensure_schema(
            config.catalog_name,
            config.schema_name,
            comment="Circulation datasets shared across analytics engines.",
        )
        table_meta = self._catalog_client.register_external_delta_table(
            catalog_name=config.catalog_name,
            schema_name=config.schema_name,
            table_name=config.table_name,
            storage_location=written_path.as_uri(),
            columns=LIBRARY_LOANS_UC_COLUMNS,
            comment="Synthetic library book loans queried identically across engines.",
        )

        engine_results = tuple(
            engine.query_library_loans(
                endpoint=config.endpoint,
                catalog_name=config.catalog_name,
                schema_name=config.schema_name,
                table_name=config.table_name,
                token=config.admin_token,
            )
            for engine in self._engines
        )
        agreement = self._comparator.compare(engine_results)

        access_check = None
        if verify_access and self._access_verifier is not None:
            access_check = self._access_verifier.verify(config)

        return PocRunSummary(
            table=table_meta,
            row_count_written=len(loans),
            engine_results=engine_results,
            agreement=agreement,
            access_check=access_check,
        )
