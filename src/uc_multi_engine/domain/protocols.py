"""Segregated protocol interfaces following ISP and DIP."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

from uc_multi_engine.domain.models import (
    AgreementReport,
    EngineQueryResult,
    LibraryLoan,
    TableMetadata,
)


@runtime_checkable
class LoanGenerator(Protocol):
    """Generates synthetic library loan records."""

    def generate(self, count: int) -> tuple[LibraryLoan, ...]:
        """Return a deterministic tuple of synthetic library loans."""
        ...


@runtime_checkable
class DeltaTableWriter(Protocol):
    """Writes library loan records into a Delta Lake table."""

    def write(self, loans: Sequence[LibraryLoan], destination: Path) -> Path:
        """Persist loans as a Delta table at destination and return its resolved path."""
        ...


@runtime_checkable
class TableCatalogClient(Protocol):
    """Manages catalog, schema, and table registrations in Unity Catalog."""

    def ensure_catalog(self, catalog_name: str, comment: str = "") -> None:
        """Create the catalog if it does not already exist."""
        ...

    def ensure_schema(self, catalog_name: str, schema_name: str, comment: str = "") -> None:
        """Create the schema if it does not already exist."""
        ...

    def register_external_delta_table(
        self,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        storage_location: str,
        columns: Sequence[dict[str, object]],
        comment: str = "",
    ) -> TableMetadata:
        """Register (or replace) an external Delta table in Unity Catalog."""
        ...

    def get_table(self, full_name: str, token: str | None = None) -> TableMetadata:
        """Fetch table metadata from Unity Catalog using the provided or default token."""
        ...

    def probe_table_access(self, full_name: str, token: str) -> tuple[int, str]:
        """Return (HTTP status code, response body excerpt) for GET /tables/{full_name}."""
        ...


@runtime_checkable
class PermissionManager(Protocol):
    """Manages principals and table-level privileges in Unity Catalog."""

    def ensure_user(self, email: str, display_name: str) -> str:
        """Create or retrieve a UC user via SCIM2 and return the user id."""
        ...

    def grant_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        """Grant privileges on a securable to a principal."""
        ...

    def revoke_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        """Revoke privileges on a securable from a principal."""
        ...


@runtime_checkable
class TokenIssuer(Protocol):
    """Issues bearer access tokens for a Unity Catalog principal."""

    def issue_access_token(self, principal_email: str, ttl_seconds: int = 3600) -> str:
        """Return a signed JWT accepted by Unity Catalog OSS for principal_email."""
        ...


@runtime_checkable
class QueryEngine(Protocol):
    """Executes the standardized library loan aggregation query against Unity Catalog."""

    @property
    def name(self) -> str:
        """Human-readable engine name."""
        ...

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        """Query the governed table and return normalized aggregate results."""
        ...


@runtime_checkable
class ResultComparator(Protocol):
    """Compares query results across multiple engines for exact agreement."""

    def compare(self, results: Sequence[EngineQueryResult]) -> AgreementReport:
        """Verify that every engine returned identical totals and breakdowns."""
        ...
