"""Immutable domain value objects for the library loans multi-engine POC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class LibraryLoan:
    """Single library book loan record stored in the shared Delta Lake table."""

    loan_id: int
    book_title: str
    author: str
    genre: str
    branch: str
    borrower_id: str
    loan_date: date
    due_date: date
    return_date: date | None
    status: str  # "returned" | "active" | "overdue"
    days_borrowed: int


@dataclass(frozen=True, slots=True)
class BranchSummary:
    """Aggregated loan metrics for a single library branch."""

    branch: str
    total_loans: int
    active_loans: int
    overdue_loans: int
    returned_loans: int


@dataclass(frozen=True, slots=True)
class GenreSummary:
    """Aggregated loan metrics for a single book genre."""

    genre: str
    total_loans: int
    overdue_loans: int


@dataclass(frozen=True, slots=True)
class EngineQueryResult:
    """Normalized query output returned by every QueryEngine implementation."""

    engine_name: str
    table_full_name: str
    total_loans: int
    active_loans: int
    overdue_loans: int
    returned_loans: int
    branch_summaries: tuple[BranchSummary, ...]
    genre_summaries: tuple[GenreSummary, ...]
    elapsed_ms: float


@dataclass(frozen=True, slots=True)
class AgreementReport:
    """Cross-engine consistency verification result."""

    all_match: bool
    baseline_engine: str
    compared_engines: tuple[str, ...]
    discrepancies: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccessCheckResult:
    """Outcome of testing read access before and after revoking SELECT."""

    principal: str
    table_full_name: str
    granted_read_succeeded: bool
    granted_row_count: int | None
    revoked_rest_status_code: int
    revoked_rest_denied: bool
    revoked_engine_denied: bool
    revoked_engine_error: str | None

    @property
    def passed(self) -> bool:
        """Return True when access worked while granted and failed once revoked."""
        return (
            self.granted_read_succeeded and self.revoked_rest_denied and self.revoked_engine_denied
        )


@dataclass(frozen=True, slots=True)
class TableMetadata:
    """Catalog metadata describing a registered Unity Catalog table."""

    catalog_name: str
    schema_name: str
    table_name: str
    storage_location: str
    data_source_format: str
    table_type: str

    @property
    def full_name(self) -> str:
        """Return the three-level Unity Catalog table name."""
        return f"{self.catalog_name}.{self.schema_name}.{self.table_name}"


@dataclass(frozen=True, slots=True)
class CatalogConfig:
    """Connection and naming settings for Unity Catalog OSS."""

    endpoint: str
    catalog_name: str = "library"
    schema_name: str = "circulation"
    table_name: str = "library_loans"
    admin_token: str = ""

    @property
    def full_table_name(self) -> str:
        """Return catalog.schema.table."""
        return f"{self.catalog_name}.{self.schema_name}.{self.table_name}"


@dataclass(frozen=True, slots=True)
class PocRunSummary:
    """End-to-end execution result returned by the POC orchestrator."""

    table: TableMetadata
    row_count_written: int
    engine_results: tuple[EngineQueryResult, ...]
    agreement: AgreementReport
    access_check: AccessCheckResult | None
