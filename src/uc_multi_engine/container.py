"""Composition root wiring concrete implementations into abstract protocols (DIP)."""

from __future__ import annotations

from pathlib import Path

from uc_multi_engine.catalog.client import UnityCatalogRestClient
from uc_multi_engine.catalog.tokens import RsaJwtTokenIssuer
from uc_multi_engine.data.generator import DeterministicLibraryLoanGenerator
from uc_multi_engine.data.writer import DeltaRsTableWriter
from uc_multi_engine.domain.models import CatalogConfig
from uc_multi_engine.domain.protocols import QueryEngine
from uc_multi_engine.engines.deltars_engine import DeltaRsEngine
from uc_multi_engine.engines.duckdb_engine import DuckDBEngine
from uc_multi_engine.engines.spark_engine import SparkEngine
from uc_multi_engine.orchestrator import MultiEnginePocOrchestrator
from uc_multi_engine.verification.access_verifier import AccessRevocationVerifier
from uc_multi_engine.verification.comparator import CrossEngineResultComparator


def build_orchestrator(
    config: CatalogConfig,
    *,
    seed: int = 42,
    private_key_path: Path | None = None,
    java_home: Path | None = None,
    include_spark: bool = True,
) -> MultiEnginePocOrchestrator:
    """Assemble the complete POC dependency graph."""
    catalog_client = UnityCatalogRestClient(
        endpoint=config.endpoint,
        admin_token=config.admin_token,
    )

    duckdb_engine = DuckDBEngine()
    engines: list[QueryEngine] = [duckdb_engine]
    if include_spark:
        engines.append(SparkEngine(java_home=java_home))
    engines.append(DeltaRsEngine(catalog_client=catalog_client))

    access_verifier: AccessRevocationVerifier | None = None
    if private_key_path is not None and private_key_path.exists():
        token_issuer = RsaJwtTokenIssuer(private_key_path=private_key_path)
        access_verifier = AccessRevocationVerifier(
            catalog_client=catalog_client,
            permission_manager=catalog_client,
            token_issuer=token_issuer,
            verification_engine=duckdb_engine,
        )

    return MultiEnginePocOrchestrator(
        loan_generator=DeterministicLibraryLoanGenerator(seed=seed),
        table_writer=DeltaRsTableWriter(),
        catalog_client=catalog_client,
        engines=engines,
        comparator=CrossEngineResultComparator(),
        access_verifier=access_verifier,
    )
