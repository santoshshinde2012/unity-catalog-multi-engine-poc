"""Query engine implementations adhering to the QueryEngine protocol (OCP & LSP)."""

from uc_multi_engine.engines.deltars_engine import DeltaRsEngine
from uc_multi_engine.engines.duckdb_engine import DuckDBEngine
from uc_multi_engine.engines.spark_engine import SparkEngine

__all__ = [
    "DeltaRsEngine",
    "DuckDBEngine",
    "SparkEngine",
]
