"""Multi-principal RBAC matrix and DML/schema-evolution parity experiments for Unity Catalog OSS."""

from uc_multi_engine.experiments.deep_verification import (
    DmlSchemaParityExperiment,
    DmlSchemaParityResult,
    EngineEvolvedCheck,
    MultiPrincipalRbacMatrixExperiment,
    RbacMatrixEntry,
    RbacMatrixResult,
    UcDeepExperimentReport,
    UcDeepExperimentSuite,
)

__all__ = [
    "DmlSchemaParityExperiment",
    "DmlSchemaParityResult",
    "EngineEvolvedCheck",
    "MultiPrincipalRbacMatrixExperiment",
    "RbacMatrixEntry",
    "RbacMatrixResult",
    "UcDeepExperimentReport",
    "UcDeepExperimentSuite",
]
