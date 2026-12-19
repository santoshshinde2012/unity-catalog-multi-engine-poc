"""Unit tests for AccessRevocationVerifier using protocol doubles (DIP)."""

from __future__ import annotations

from collections.abc import Sequence

from uc_multi_engine.domain.models import (
    CatalogConfig,
    EngineQueryResult,
    TableMetadata,
)
from uc_multi_engine.verification.access_verifier import AccessRevocationVerifier


class _FakeCatalogAndPermissions:
    def __init__(self) -> None:
        self.users: set[str] = set()
        self.table_select: set[str] = set()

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
        return TableMetadata("library", "circulation", "library_loans", "/tmp", "DELTA", "EXTERNAL")

    def probe_table_access(self, full_name: str, token: str) -> tuple[int, str]:
        _ = full_name
        principal = token.removeprefix("tok:")
        if principal in self.table_select:
            return 200, '{"name":"library_loans"}'
        return 403, '{"error_code":"PERMISSION_DENIED"}'

    def ensure_user(self, email: str, display_name: str) -> str:
        _ = display_name
        self.users.add(email)
        return f"uid:{email}"

    def grant_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        _ = full_name
        if securable_type == "table" and "SELECT" in privileges:
            self.table_select.add(principal)

    def revoke_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        _ = full_name
        if securable_type == "table" and "SELECT" in privileges:
            self.table_select.discard(principal)


class _FakeTokenIssuer:
    def issue_access_token(self, principal_email: str, ttl_seconds: int = 3600) -> str:
        _ = ttl_seconds
        return f"tok:{principal_email}"


class _FakeAuthAwareEngine:
    def __init__(self, store: _FakeCatalogAndPermissions) -> None:
        self._store = store

    @property
    def name(self) -> str:
        return "FakeEngine"

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        _ = endpoint
        principal = token.removeprefix("tok:")
        if principal not in self._store.table_select:
            raise PermissionError("HTTP 403 Forbidden: SELECT privilege revoked")
        return EngineQueryResult(
            engine_name=self.name,
            table_full_name=f"{catalog_name}.{schema_name}.{table_name}",
            total_loans=200,
            active_loans=40,
            overdue_loans=30,
            returned_loans=130,
            branch_summaries=(),
            genre_summaries=(),
            elapsed_ms=1.0,
        )


def test_access_verifier_passes_when_select_is_granted_then_revoked() -> None:
    store = _FakeCatalogAndPermissions()
    verifier = AccessRevocationVerifier(
        catalog_client=store,
        permission_manager=store,
        token_issuer=_FakeTokenIssuer(),
        verification_engine=_FakeAuthAwareEngine(store),
    )
    result = verifier.verify(CatalogConfig(endpoint="http://127.0.0.1:18080"))
    assert result.passed is True
    assert result.granted_read_succeeded is True
    assert result.granted_row_count == 200
    assert result.revoked_rest_status_code == 403
    assert result.revoked_rest_denied is True
    assert result.revoked_engine_denied is True
    assert "403" in (result.revoked_engine_error or "")
