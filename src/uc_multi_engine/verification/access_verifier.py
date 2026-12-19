"""Verifies Unity Catalog privilege grant and live SELECT revocation."""

from __future__ import annotations

from uc_multi_engine.domain.models import AccessCheckResult, CatalogConfig
from uc_multi_engine.domain.protocols import (
    PermissionManager,
    QueryEngine,
    TableCatalogClient,
    TokenIssuer,
)


class AccessRevocationVerifier:
    """Provisions a test principal, verifies SELECT access, revokes it, and verifies denial."""

    def __init__(
        self,
        catalog_client: TableCatalogClient,
        permission_manager: PermissionManager,
        token_issuer: TokenIssuer,
        verification_engine: QueryEngine,
    ) -> None:
        self._catalog_client = catalog_client
        self._permission_manager = permission_manager
        self._token_issuer = token_issuer
        self._engine = verification_engine

    def verify(
        self,
        config: CatalogConfig,
        principal_email: str = "analyst@library.local",
        principal_display_name: str = "Library Analyst",
    ) -> AccessCheckResult:
        """Run grant -> query -> revoke -> verify-denied end to end."""
        full_schema = f"{config.catalog_name}.{config.schema_name}"
        full_table = config.full_table_name

        self._permission_manager.ensure_user(principal_email, principal_display_name)
        self._permission_manager.grant_privileges(
            "catalog", config.catalog_name, principal_email, ["USE CATALOG"]
        )
        self._permission_manager.grant_privileges(
            "schema", full_schema, principal_email, ["USE SCHEMA"]
        )
        self._permission_manager.grant_privileges("table", full_table, principal_email, ["SELECT"])

        principal_token = self._token_issuer.issue_access_token(principal_email)

        granted_succeeded = False
        granted_row_count: int | None = None
        try:
            granted_result = self._engine.query_library_loans(
                endpoint=config.endpoint,
                catalog_name=config.catalog_name,
                schema_name=config.schema_name,
                table_name=config.table_name,
                token=principal_token,
            )
            granted_succeeded = granted_result.total_loans > 0
            granted_row_count = granted_result.total_loans
        except Exception:
            granted_succeeded = False

        # Revoke SELECT on the table
        self._permission_manager.revoke_privileges("table", full_table, principal_email, ["SELECT"])

        rest_status, _ = self._catalog_client.probe_table_access(full_table, principal_token)
        rest_denied = rest_status in (401, 403, 404)

        engine_denied = False
        engine_error: str | None = None
        try:
            self._engine.query_library_loans(
                endpoint=config.endpoint,
                catalog_name=config.catalog_name,
                schema_name=config.schema_name,
                table_name=config.table_name,
                token=principal_token,
            )
        except Exception as exc:
            engine_denied = True
            engine_error = f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]}"

        return AccessCheckResult(
            principal=principal_email,
            table_full_name=full_table,
            granted_read_succeeded=granted_succeeded,
            granted_row_count=granted_row_count,
            revoked_rest_status_code=rest_status,
            revoked_rest_denied=rest_denied,
            revoked_engine_denied=engine_denied,
            revoked_engine_error=engine_error,
        )
