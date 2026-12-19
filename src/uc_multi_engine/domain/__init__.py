"""Immutable domain models and segregated protocol interfaces."""

from uc_multi_engine.domain.models import (
    AccessCheckResult,
    AgreementReport,
    BranchSummary,
    CatalogConfig,
    EngineQueryResult,
    GenreSummary,
    LibraryLoan,
    PocRunSummary,
    TableMetadata,
)
from uc_multi_engine.domain.protocols import (
    DeltaTableWriter,
    LoanGenerator,
    PermissionManager,
    QueryEngine,
    ResultComparator,
    TableCatalogClient,
    TokenIssuer,
)

__all__ = [
    "AccessCheckResult",
    "AgreementReport",
    "BranchSummary",
    "CatalogConfig",
    "DeltaTableWriter",
    "EngineQueryResult",
    "GenreSummary",
    "LibraryLoan",
    "LoanGenerator",
    "PermissionManager",
    "PocRunSummary",
    "QueryEngine",
    "ResultComparator",
    "TableCatalogClient",
    "TableMetadata",
    "TokenIssuer",
]
