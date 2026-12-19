"""PySpark query engine using Unity Catalog UCSingleCatalog and Delta Lake."""

from __future__ import annotations

import os
import time
from pathlib import Path

from pyspark.sql import SparkSession

from uc_multi_engine.domain.models import (
    BranchSummary,
    EngineQueryResult,
    GenreSummary,
)


def _default_spark_packages() -> str:
    """Resolve matching Delta Spark and Unity Catalog Spark Maven coordinates."""
    import pyspark

    parts = pyspark.__version__.split(".")
    minor_key = f"{parts[0]}.{parts[1]}" if len(parts) >= 2 else "4.3"
    delta_version = "4.5.0"
    uc_version = "0.8.0"
    return (
        f"io.delta:delta-spark_{minor_key}_2.13:{delta_version},"
        f"io.unitycatalog:unitycatalog-spark_{minor_key}_2.13:{uc_version}"
    )


class SparkEngine:
    """Queries a Unity Catalog Delta table via PySpark and UCSingleCatalog."""

    def __init__(
        self,
        packages: str | None = None,
        java_home: Path | None = None,
    ) -> None:
        self._packages = packages or _default_spark_packages()
        self._java_home = java_home

    @property
    def name(self) -> str:
        """Engine identifier."""
        return "PySpark"

    def query_library_loans(
        self,
        endpoint: str,
        catalog_name: str,
        schema_name: str,
        table_name: str,
        token: str,
    ) -> EngineQueryResult:
        """Start a local SparkSession attached to Unity Catalog OSS and run aggregates."""
        start = time.perf_counter()
        full_name = f"{catalog_name}.{schema_name}.{table_name}"

        if self._java_home is not None:
            os.environ["JAVA_HOME"] = str(self._java_home)
            java_bin = str(self._java_home / "bin")
            if java_bin not in os.environ.get("PATH", ""):
                os.environ["PATH"] = f"{java_bin}:{os.environ.get('PATH', '')}"

        builder = (
            SparkSession.builder.master("local[2]")
            .appName("uc-multi-engine-poc-spark")
            .config("spark.jars.packages", self._packages)
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config(
                "spark.sql.catalog.spark_catalog",
                "org.apache.spark.sql.delta.catalog.DeltaCatalog",
            )
            .config(
                f"spark.sql.catalog.{catalog_name}",
                "io.unitycatalog.spark.UCSingleCatalog",
            )
            .config(f"spark.sql.catalog.{catalog_name}.uri", endpoint.rstrip("/"))
            .config(f"spark.sql.catalog.{catalog_name}.token", token)
            .config("spark.sql.defaultCatalog", catalog_name)
            .config("spark.ui.enabled", "false")
            .config("spark.driver.bindAddress", "127.0.0.1")
            .config("spark.driver.host", "127.0.0.1")
        )

        spark = builder.getOrCreate()
        spark.sparkContext.setLogLevel("ERROR")
        try:
            totals_row = spark.sql(
                f"""
                SELECT
                    COUNT(*) AS total_loans,
                    SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END) AS overdue_loans,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END) AS returned_loans
                FROM {full_name}
                """
            ).collect()[0]

            branch_rows = spark.sql(
                f"""
                SELECT
                    branch,
                    COUNT(*) AS total_loans,
                    SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END) AS overdue_loans,
                    SUM(CASE WHEN status = 'returned' THEN 1 ELSE 0 END) AS returned_loans
                FROM {full_name}
                GROUP BY branch
                ORDER BY branch ASC
                """
            ).collect()

            genre_rows = spark.sql(
                f"""
                SELECT
                    genre,
                    COUNT(*) AS total_loans,
                    SUM(CASE WHEN status = 'overdue' THEN 1 ELSE 0 END) AS overdue_loans
                FROM {full_name}
                GROUP BY genre
                ORDER BY genre ASC
                """
            ).collect()

            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return EngineQueryResult(
                engine_name=self.name,
                table_full_name=full_name,
                total_loans=int(totals_row["total_loans"]),
                active_loans=int(totals_row["active_loans"]),
                overdue_loans=int(totals_row["overdue_loans"]),
                returned_loans=int(totals_row["returned_loans"]),
                branch_summaries=tuple(
                    BranchSummary(
                        branch=str(r["branch"]),
                        total_loans=int(r["total_loans"]),
                        active_loans=int(r["active_loans"]),
                        overdue_loans=int(r["overdue_loans"]),
                        returned_loans=int(r["returned_loans"]),
                    )
                    for r in branch_rows
                ),
                genre_summaries=tuple(
                    GenreSummary(
                        genre=str(r["genre"]),
                        total_loans=int(r["total_loans"]),
                        overdue_loans=int(r["overdue_loans"]),
                    )
                    for r in genre_rows
                ),
                elapsed_ms=round(elapsed_ms, 2),
            )
        finally:
            spark.stop()
