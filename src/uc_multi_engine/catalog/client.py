"""Unity Catalog OSS REST client implementing TableCatalogClient and PermissionManager."""

from __future__ import annotations

from collections.abc import Sequence

import httpx

from uc_multi_engine.domain.models import TableMetadata


class UnityCatalogError(RuntimeError):
    """Raised when Unity Catalog OSS returns an unexpected HTTP error."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"Unity Catalog HTTP {status_code}: {message}")
        self.status_code = status_code
        self.message = message


class UnityCatalogRestClient:
    """HTTP client for Unity Catalog OSS REST and SCIM2 APIs."""

    def __init__(
        self,
        endpoint: str,
        admin_token: str = "",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._admin_token = admin_token
        self._timeout = timeout_seconds

    def _headers(self, token: str | None = None) -> dict[str, str]:
        effective = self._admin_token if token is None else token
        headers = {
            "Accept": "application/scim+json, application/json",
            "Content-Type": "application/json",
        }
        if effective:
            headers["Authorization"] = f"Bearer {effective}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, object] | None = None,
        params: dict[str, str] | None = None,
        token: str | None = None,
    ) -> httpx.Response:
        url = f"{self._endpoint}{path}"
        with httpx.Client(timeout=self._timeout) as client:
            return client.request(
                method,
                url,
                headers=self._headers(token),
                json=json_body,
                params=params,
            )

    def ensure_catalog(self, catalog_name: str, comment: str = "") -> None:
        """Create the catalog if it does not already exist."""
        check = self._request("GET", f"/api/2.1/unity-catalog/catalogs/{catalog_name}")
        if check.status_code == 200:
            return
        if check.status_code not in (404,):
            raise UnityCatalogError(check.status_code, check.text)

        created = self._request(
            "POST",
            "/api/2.1/unity-catalog/catalogs",
            json_body={"name": catalog_name, "comment": comment},
        )
        if created.status_code not in (200, 201, 409):
            raise UnityCatalogError(created.status_code, created.text)

    def ensure_schema(
        self,
        catalog_name: str,
        schema_name: str,
        comment: str = "",
    ) -> None:
        """Create the schema if it does not already exist."""
        full_name = f"{catalog_name}.{schema_name}"
        check = self._request("GET", f"/api/2.1/unity-catalog/schemas/{full_name}")
        if check.status_code == 200:
            return
        if check.status_code not in (404,):
            raise UnityCatalogError(check.status_code, check.text)

        created = self._request(
            "POST",
            "/api/2.1/unity-catalog/schemas",
            json_body={
                "name": schema_name,
                "catalog_name": catalog_name,
                "comment": comment,
            },
        )
        if created.status_code not in (200, 201, 409):
            raise UnityCatalogError(created.status_code, created.text)

    def register_external_delta_table(
        self,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        storage_location: str,
        columns: Sequence[dict[str, object]],
        comment: str = "",
    ) -> TableMetadata:
        """Register (replacing any previous registration) an external Delta table."""
        full_name = f"{catalog_name}.{schema_name}.{table_name}"
        existing = self._request("GET", f"/api/2.1/unity-catalog/tables/{full_name}")
        if existing.status_code == 200:
            deleted = self._request("DELETE", f"/api/2.1/unity-catalog/tables/{full_name}")
            if deleted.status_code not in (200, 204, 404):
                raise UnityCatalogError(deleted.status_code, deleted.text)

        payload: dict[str, object] = {
            "name": table_name,
            "catalog_name": catalog_name,
            "schema_name": schema_name,
            "table_type": "EXTERNAL",
            "data_source_format": "DELTA",
            "storage_location": storage_location,
            "columns": list(columns),
            "comment": comment,
        }
        resp = self._request("POST", "/api/2.1/unity-catalog/tables", json_body=payload)
        if resp.status_code not in (200, 201):
            raise UnityCatalogError(resp.status_code, resp.text)

        return self._parse_table_metadata(resp.json())

    def get_table(self, full_name: str, token: str | None = None) -> TableMetadata:
        """Retrieve table metadata using the given token (or admin token by default)."""
        resp = self._request(
            "GET",
            f"/api/2.1/unity-catalog/tables/{full_name}",
            token=token,
        )
        if resp.status_code != 200:
            raise UnityCatalogError(resp.status_code, resp.text)
        return self._parse_table_metadata(resp.json())

    def probe_table_access(self, full_name: str, token: str) -> tuple[int, str]:
        """Probe GET /tables/{full_name} with a principal token and return (status, body)."""
        resp = self._request(
            "GET",
            f"/api/2.1/unity-catalog/tables/{full_name}",
            token=token,
        )
        return resp.status_code, resp.text[:300]

    def ensure_user(self, email: str, display_name: str) -> str:
        """Create or fetch a Unity Catalog user via SCIM2."""
        listed = self._request(
            "GET",
            "/api/1.0/unity-control/scim2/Users",
            params={"filter": f'userName eq "{email}"'},
        )
        if listed.status_code == 200:
            resources = listed.json().get("Resources", [])
            if resources:
                return str(resources[0]["id"])

        created = self._request(
            "POST",
            "/api/1.0/unity-control/scim2/Users",
            json_body={
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "userName": email,
                "displayName": display_name,
                "active": True,
                "emails": [{"value": email, "primary": True}],
            },
        )
        if created.status_code not in (200, 201):
            raise UnityCatalogError(created.status_code, created.text)
        return str(created.json()["id"])

    def grant_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        """Grant privileges to a principal on a Unity Catalog securable."""
        resp = self._request(
            "PATCH",
            f"/api/2.1/unity-catalog/permissions/{securable_type}/{full_name}",
            json_body={
                "changes": [
                    {
                        "principal": principal,
                        "add": list(privileges),
                        "remove": [],
                    }
                ]
            },
        )
        if resp.status_code != 200:
            raise UnityCatalogError(resp.status_code, resp.text)

    def revoke_privileges(
        self,
        securable_type: str,
        full_name: str,
        principal: str,
        privileges: Sequence[str],
    ) -> None:
        """Revoke privileges from a principal on a Unity Catalog securable."""
        resp = self._request(
            "PATCH",
            f"/api/2.1/unity-catalog/permissions/{securable_type}/{full_name}",
            json_body={
                "changes": [
                    {
                        "principal": principal,
                        "add": [],
                        "remove": list(privileges),
                    }
                ]
            },
        )
        if resp.status_code != 200:
            raise UnityCatalogError(resp.status_code, resp.text)

    @staticmethod
    def _parse_table_metadata(data: dict[str, object]) -> TableMetadata:
        return TableMetadata(
            catalog_name=str(data["catalog_name"]),
            schema_name=str(data["schema_name"]),
            table_name=str(data["name"]),
            storage_location=str(data["storage_location"]),
            data_source_format=str(data.get("data_source_format", "DELTA")),
            table_type=str(data.get("table_type", "EXTERNAL")),
        )
