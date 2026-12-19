"""Delta-RS query engine that resolves table location via Unity Catalog OSS REST API."""

from __future__ import annotations

import time
from collections import defaultdict
from urllib.parse import unquote, urlparse

from deltalake import DeltaTable

from uc_multi_engine.domain.models import (
    BranchSummary,
    EngineQueryResult,
    GenreSummary,
)
from uc_multi_engine.domain.protocols import TableCatalogClient


def _normalize_storage_path(storage_location: str) -> str:
    if storage_location.startswith("file://"):
        parsed = urlparse(storage_location)
        return unquote(parsed.path)
    return storage_location


class DeltaRsEngine:
    """Resolves governed table metadata via Unity Catalog REST and reads via delta-rs."""

    def __init__(self, catalog_client: TableCatalogClient) -> None:
        self._catalog_client = catalog_client

    @property
    def name(self) -> str:
        """Engine identifier."""
        return "Delta-RS (UC REST)"

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        """Resolve the table through Unity Catalog REST and aggregate with delta-rs."""
        _ = endpoint
        start = time.perf_counter()
        full_name = f"{catalog_name}.{schema_name}.{table_name}"

        metadata = self._catalog_client.get_table(full_name, token=token)
        local_path = _normalize_storage_path(metadata.storage_location)

        arrow_table = DeltaTable(local_path).to_pyarrow_table(
            columns=["branch", "genre", "status"],
            engine="datafusion",
        )
        branches = arrow_table["branch"].to_pylist()
        genres = arrow_table["genre"].to_pylist()
        statuses = arrow_table["status"].to_pylist()

        total_loans = len(statuses)
        active_loans = 0
        overdue_loans = 0
        returned_loans = 0

        branch_counts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"total": 0, "active": 0, "overdue": 0, "returned": 0}
        )
        genre_counts: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "overdue": 0})

        for branch, genre, status in zip(branches, genres, statuses, strict=True):
            b = str(branch)
            g = str(genre)
            s = str(status)

            branch_counts[b]["total"] += 1
            genre_counts[g]["total"] += 1

            if s == "active":
                active_loans += 1
                branch_counts[b]["active"] += 1
            elif s == "overdue":
                overdue_loans += 1
                branch_counts[b]["overdue"] += 1
                genre_counts[g]["overdue"] += 1
            elif s == "returned":
                returned_loans += 1
                branch_counts[b]["returned"] += 1

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return EngineQueryResult(
            engine_name=self.name,
            table_full_name=full_name,
            total_loans=total_loans,
            active_loans=active_loans,
            overdue_loans=overdue_loans,
            returned_loans=returned_loans,
            branch_summaries=tuple(
                BranchSummary(
                    branch=b,
                    total_loans=vals["total"],
                    active_loans=vals["active"],
                    overdue_loans=vals["overdue"],
                    returned_loans=vals["returned"],
                )
                for b, vals in sorted(branch_counts.items())
            ),
            genre_summaries=tuple(
                GenreSummary(
                    genre=g,
                    total_loans=vals["total"],
                    overdue_loans=vals["overdue"],
                )
                for g, vals in sorted(genre_counts.items())
            ),
            elapsed_ms=round(elapsed_ms, 2),
        )
