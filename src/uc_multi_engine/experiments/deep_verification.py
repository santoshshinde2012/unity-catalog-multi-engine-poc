"""Deep Unity Catalog OSS experiments: Multi-Principal RBAC Matrix + DML/Schema Parity.

Follows SOLID principles:
- Single Responsibility: each experiment class isolates one governance or parity property.
- Dependency Inversion: depends on UnityCatalogRestClient, TokenIssuer, and QueryEngine.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from uc_multi_engine.catalog.client import UnityCatalogRestClient
from uc_multi_engine.catalog.server import LocalUCServerManager
from uc_multi_engine.catalog.tokens import RsaJwtTokenIssuer
from uc_multi_engine.data.generator import (
    LIBRARY_LOANS_UC_COLUMNS,
    DeterministicLibraryLoanGenerator,
)
from uc_multi_engine.data.writer import DeltaRsTableWriter
from uc_multi_engine.domain.models import CatalogConfig
from uc_multi_engine.engines.deltars_engine import DeltaRsEngine
from uc_multi_engine.engines.duckdb_engine import DuckDBEngine
from uc_multi_engine.engines.spark_engine import SparkEngine
from uc_multi_engine.verification.comparator import CrossEngineResultComparator


@dataclass(frozen=True)
class RbacMatrixEntry:
    """Measured access outcome for one principal state across REST, DuckDB, and PySpark."""

    principal: str
    role_state: str
    expected_allowed: bool
    rest_status_code: int
    rest_allowed: bool
    duckdb_allowed: bool
    spark_allowed: bool
    duckdb_row_count: int | None
    spark_row_count: int | None
    matches_expectation: bool


@dataclass(frozen=True)
class RbacMatrixResult:
    """Complete multi-principal Casbin RBAC enforcement matrix."""

    entries: list[RbacMatrixEntry]
    all_matched: bool


@dataclass(frozen=True)
class EngineEvolvedCheck:
    """Per-engine verification of evolved Delta schema and late_fee_usd parity."""

    engine_name: str
    total_loans: int
    has_late_fee_column: bool
    null_late_fee_rows: int
    populated_late_fee_rows: int
    total_late_fee_usd: float


@dataclass(frozen=True)
class DmlSchemaParityResult:
    """Multi-engine parity proof after Delta Lake append + schema evolution (late_fee_usd)."""

    initial_rows: int
    appended_rows: int
    expected_total_rows: int
    delta_version_after_dml: int
    comparator_all_agree: bool
    comparator_discrepancies: list[str]
    engine_checks: list[EngineEvolvedCheck]
    all_engines_schema_and_sum_match: bool


@dataclass(frozen=True)
class UcDeepExperimentReport:
    """Combined machine-readable report for Unity Catalog OSS deep verification."""

    rbac_matrix: RbacMatrixResult
    dml_schema_parity: DmlSchemaParityResult

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2) + "\n"


def _probe_duckdb(
    engine: DuckDBEngine,
    endpoint: str,
    config: CatalogConfig,
    token: str,
) -> tuple[bool, int | None]:
    try:
        res = engine.query_library_loans(
            endpoint=endpoint,
            catalog_name=config.catalog_name,
            schema_name=config.schema_name,
            table_name=config.table_name,
            token=token,
        )
        return True, res.total_loans
    except Exception:
        return False, None


def _probe_spark(
    engine: SparkEngine,
    endpoint: str,
    config: CatalogConfig,
    token: str,
) -> tuple[bool, int | None]:
    try:
        res = engine.query_library_loans(
            endpoint=endpoint,
            catalog_name=config.catalog_name,
            schema_name=config.schema_name,
            table_name=config.table_name,
            token=token,
        )
        return True, res.total_loans
    except Exception:
        return False, None


class MultiPrincipalRbacMatrixExperiment:
    """Verifies Casbin RBAC across 4 principal states on REST API, DuckDB, and PySpark."""

    def __init__(
        self,
        client: UnityCatalogRestClient,
        token_issuer: RsaJwtTokenIssuer,
        endpoint: str,
        admin_token: str,
        duckdb_engine: DuckDBEngine,
        spark_engine: SparkEngine,
    ) -> None:
        self._client = client
        self._tokens = token_issuer
        self._endpoint = endpoint
        self._admin_token = admin_token
        self._duckdb = duckdb_engine
        self._spark = spark_engine

    def run(self, config: CatalogConfig) -> RbacMatrixResult:
        entries: list[RbacMatrixEntry] = []
        full_schema = f"{config.catalog_name}.{config.schema_name}"
        full_table = config.full_table_name

        # 1. Admin (service admin token) -> ALLOWED
        entries.append(
            self._evaluate_state(
                principal="admin",
                role_state="metastore_admin",
                token=self._admin_token,
                config=config,
                expected_allowed=True,
            )
        )

        # 2. Analyst GRANTED USE CATALOG + USE SCHEMA + SELECT -> ALLOWED
        analyst_email = "analyst@library.local"
        self._client.ensure_user(analyst_email, "Library Analyst")
        self._client.grant_privileges(
            "catalog", config.catalog_name, analyst_email, ["USE CATALOG"]
        )
        self._client.grant_privileges("schema", full_schema, analyst_email, ["USE SCHEMA"])
        self._client.grant_privileges("table", full_table, analyst_email, ["SELECT"])
        analyst_token = self._tokens.issue_access_token(analyst_email)
        entries.append(
            self._evaluate_state(
                principal=analyst_email,
                role_state="analyst_granted_select",
                token=analyst_token,
                config=config,
                expected_allowed=True,
            )
        )

        # 3. Analyst REVOKED SELECT -> DENIED
        self._client.revoke_privileges("table", full_table, analyst_email, ["SELECT"])
        entries.append(
            self._evaluate_state(
                principal=analyst_email,
                role_state="analyst_revoked_select",
                token=analyst_token,
                config=config,
                expected_allowed=False,
            )
        )

        # 4. External Viewer UNAUTHORIZED (zero grants) -> DENIED
        viewer_email = "viewer@external.local"
        self._client.ensure_user(viewer_email, "External Viewer")
        viewer_token = self._tokens.issue_access_token(viewer_email)
        entries.append(
            self._evaluate_state(
                principal=viewer_email,
                role_state="viewer_unauthorized",
                token=viewer_token,
                config=config,
                expected_allowed=False,
            )
        )

        return RbacMatrixResult(
            entries=entries,
            all_matched=all(e.matches_expectation for e in entries),
        )

    def _evaluate_state(
        self,
        *,
        principal: str,
        role_state: str,
        token: str,
        config: CatalogConfig,
        expected_allowed: bool,
    ) -> RbacMatrixEntry:
        rest_code, _ = self._client.probe_table_access(config.full_table_name, token=token)
        rest_ok = rest_code == 200
        dk_ok, dk_rows = _probe_duckdb(self._duckdb, self._endpoint, config, token)
        sp_ok, sp_rows = _probe_spark(self._spark, self._endpoint, config, token)
        matched = (
            rest_ok == expected_allowed and dk_ok == expected_allowed and sp_ok == expected_allowed
        )
        return RbacMatrixEntry(
            principal=principal,
            role_state=role_state,
            expected_allowed=expected_allowed,
            rest_status_code=rest_code,
            rest_allowed=rest_ok,
            duckdb_allowed=dk_ok,
            spark_allowed=sp_ok,
            duckdb_row_count=dk_rows,
            spark_row_count=sp_rows,
            matches_expectation=matched,
        )


def append_evolved_loans_with_late_fee(
    table_path: Path, start_loan_id: int = 201, count: int = 50
) -> int:
    """Append count new loans with a new nullable late_fee_usd column via Delta schema merge."""
    base_date = date.fromordinal(730200)
    genres = ["Science Fiction", "History", "Mystery", "Technology", "Biography"]
    branches = ["Central", "Eastside", "Northgate", "Westend"]

    rows = {
        "loan_id": [],
        "book_title": [],
        "author": [],
        "genre": [],
        "branch": [],
        "borrower_id": [],
        "loan_date": [],
        "due_date": [],
        "return_date": [],
        "status": [],
        "days_borrowed": [],
        "late_fee_usd": [],
    }
    for idx in range(count):
        lid = start_loan_id + idx
        loan_d = base_date + timedelta(days=idx % 14)
        due_d = loan_d + timedelta(days=14)
        is_overdue = (idx % 5) == 0
        status = "overdue" if is_overdue else "returned"
        ret_d = None if is_overdue else (loan_d + timedelta(days=10))
        days_b = 18 if is_overdue else 10
        late_fee = 2.50 if is_overdue else 0.00

        rows["loan_id"].append(lid)
        rows["book_title"].append(f"Evolved Book {lid}")
        rows["author"].append(f"Author {lid % 10}")
        rows["genre"].append(genres[idx % len(genres)])
        rows["branch"].append(branches[idx % len(branches)])
        rows["borrower_id"].append(f"BRW-{lid:04d}")
        rows["loan_date"].append(loan_d)
        rows["due_date"].append(due_d)
        rows["return_date"].append(ret_d)
        rows["status"].append(status)
        rows["days_borrowed"].append(days_b)
        rows["late_fee_usd"].append(late_fee)

    evolved_schema = pa.schema(
        [
            pa.field("loan_id", pa.int64(), nullable=False),
            pa.field("book_title", pa.string(), nullable=False),
            pa.field("author", pa.string(), nullable=False),
            pa.field("genre", pa.string(), nullable=False),
            pa.field("branch", pa.string(), nullable=False),
            pa.field("borrower_id", pa.string(), nullable=False),
            pa.field("loan_date", pa.date32(), nullable=False),
            pa.field("due_date", pa.date32(), nullable=False),
            pa.field("return_date", pa.date32(), nullable=True),
            pa.field("status", pa.string(), nullable=False),
            pa.field("days_borrowed", pa.int32(), nullable=False),
            pa.field("late_fee_usd", pa.float64(), nullable=True),
        ]
    )
    table = pa.table(rows, schema=evolved_schema)
    write_deltalake(
        str(table_path),
        table,
        mode="append",
        schema_mode="merge",
    )
    return DeltaTable(str(table_path)).version()


class DmlSchemaParityExperiment:
    """Verifies Delta append + schema evolution parity across DuckDB, PySpark, and Delta-RS."""

    def __init__(
        self,
        client: UnityCatalogRestClient,
        endpoint: str,
        admin_token: str,
        duckdb_engine: DuckDBEngine,
        spark_engine: SparkEngine,
        deltars_engine: DeltaRsEngine,
    ) -> None:
        self._client = client
        self._endpoint = endpoint
        self._admin_token = admin_token
        self._duckdb = duckdb_engine
        self._spark = spark_engine
        self._deltars = deltars_engine

    def run(
        self,
        config: CatalogConfig,
        table_path: Path,
        initial_rows: int = 200,
        appended_rows: int = 50,
    ) -> DmlSchemaParityResult:
        delta_version = append_evolved_loans_with_late_fee(
            table_path=table_path,
            start_loan_id=initial_rows + 1,
            count=appended_rows,
        )

        # 1. Compare full loan aggregates across all 3 engines via CrossEngineResultComparator
        dk_res = self._duckdb.query_library_loans(
            self._endpoint,
            config.catalog_name,
            config.schema_name,
            config.table_name,
            self._admin_token,
        )
        sp_res = self._spark.query_library_loans(
            self._endpoint,
            config.catalog_name,
            config.schema_name,
            config.table_name,
            self._admin_token,
        )
        dr_res = self._deltars.query_library_loans(
            self._endpoint,
            config.catalog_name,
            config.schema_name,
            config.table_name,
            self._admin_token,
        )
        agreement = CrossEngineResultComparator().compare([dk_res, sp_res, dr_res])

        # 2. Verify evolved late_fee_usd column & exact sum across all 3 engines
        checks = [
            self._check_duckdb_evolved(table_path),
            self._check_deltars_evolved(table_path),
            self._check_spark_evolved(table_path),
        ]
        expected_total = initial_rows + appended_rows
        all_match = (
            agreement.all_match
            and all(c.total_loans == expected_total for c in checks)
            and all(c.has_late_fee_column for c in checks)
            and all(c.null_late_fee_rows == initial_rows for c in checks)
            and all(c.populated_late_fee_rows == appended_rows for c in checks)
            and len({round(c.total_late_fee_usd, 2) for c in checks}) == 1
        )

        return DmlSchemaParityResult(
            initial_rows=initial_rows,
            appended_rows=appended_rows,
            expected_total_rows=expected_total,
            delta_version_after_dml=delta_version,
            comparator_all_agree=agreement.all_match,
            comparator_discrepancies=list(agreement.discrepancies),
            engine_checks=checks,
            all_engines_schema_and_sum_match=all_match,
        )

    @staticmethod
    def _check_duckdb_evolved(table_path: Path) -> EngineEvolvedCheck:
        con = duckdb.connect(":memory:")
        try:
            con.execute("INSTALL delta; LOAD delta;")
            path_sql = str(table_path).replace("'", "''")
            cols = [
                d[0]
                for d in con.execute(f"SELECT * FROM delta_scan('{path_sql}') LIMIT 0").description
            ]
            row = con.execute(
                f"""
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN late_fee_usd IS NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN late_fee_usd IS NOT NULL THEN 1 ELSE 0 END),
                    COALESCE(SUM(late_fee_usd), 0.0)
                FROM delta_scan('{path_sql}')
                """
            ).fetchone()
            return EngineEvolvedCheck(
                engine_name="DuckDB",
                total_loans=int(row[0]),
                has_late_fee_column=("late_fee_usd" in cols),
                null_late_fee_rows=int(row[1]),
                populated_late_fee_rows=int(row[2]),
                total_late_fee_usd=round(float(row[3]), 2),
            )
        finally:
            con.close()

    @staticmethod
    def _check_deltars_evolved(table_path: Path) -> EngineEvolvedCheck:
        tbl = DeltaTable(str(table_path)).to_pyarrow_table()
        has_col = "late_fee_usd" in tbl.column_names
        fees = tbl.column("late_fee_usd").to_pylist() if has_col else []
        nulls = sum(1 for v in fees if v is None)
        pops = sum(1 for v in fees if v is not None)
        total_fee = round(sum(float(v) for v in fees if v is not None), 2)
        return EngineEvolvedCheck(
            engine_name="Delta-RS",
            total_loans=tbl.num_rows,
            has_late_fee_column=has_col,
            null_late_fee_rows=nulls,
            populated_late_fee_rows=pops,
            total_late_fee_usd=total_fee,
        )

    @staticmethod
    def _check_spark_evolved(table_path: Path) -> EngineEvolvedCheck:
        from pyspark.sql import SparkSession
        from pyspark.sql import functions as sf

        spark = (
            SparkSession.builder.master("local[2]")
            .appName("uc-evolved-schema-parity")
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config(
                "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
            )
            .config("spark.jars.packages", "io.delta:delta-spark_4.3_2.13:4.5.0")
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        spark.sparkContext.setLogLevel("ERROR")
        try:
            df = spark.read.format("delta").load(str(table_path))
            has_col = "late_fee_usd" in df.columns
            row = df.agg(
                sf.count("*").alias("cnt"),
                sf.sum(sf.when(sf.col("late_fee_usd").isNull(), 1).otherwise(0)).alias("nulls"),
                sf.sum(sf.when(sf.col("late_fee_usd").isNotNull(), 1).otherwise(0)).alias("pops"),
                sf.coalesce(sf.sum("late_fee_usd"), sf.lit(0.0)).alias("fee_sum"),
            ).collect()[0]
            return EngineEvolvedCheck(
                engine_name="PySpark",
                total_loans=int(row["cnt"]),
                has_late_fee_column=has_col,
                null_late_fee_rows=int(row["nulls"]),
                populated_late_fee_rows=int(row["pops"]),
                total_late_fee_usd=round(float(row["fee_sum"]), 2),
            )
        finally:
            spark.stop()


class UcDeepExperimentSuite:
    """Starts an isolated local UC OSS v0.8.0 server, runs RBAC + DML parity, and stops cleanly."""

    def __init__(
        self,
        uc_home: Path,
        work_dir: Path,
        port: int = 18088,
        java_home: Path | None = None,
    ) -> None:
        self._uc_home = uc_home
        self._work_dir = work_dir
        self._port = port
        self._java_home = java_home

    def run_all(self, json_out: Path | None = None) -> UcDeepExperimentReport:
        if self._work_dir.exists():
            shutil.rmtree(self._work_dir)
        self._work_dir.mkdir(parents=True, exist_ok=True)

        table_path = (self._work_dir / "data" / "library_loans").resolve()
        loans = DeterministicLibraryLoanGenerator().generate(200)
        DeltaRsTableWriter().write(loans, table_path)

        with LocalUCServerManager(
            uc_home=self._uc_home,
            work_dir=self._work_dir / "uc-server",
            port=self._port,
            enable_authorization=True,
            java_home=self._java_home,
        ) as server:
            config = CatalogConfig(
                endpoint=server.endpoint,
                catalog_name="library",
                schema_name="circulation",
                table_name="library_loans",
            )
            client = UnityCatalogRestClient(
                endpoint=server.endpoint, admin_token=server.admin_token
            )
            token_issuer = RsaJwtTokenIssuer(server.private_key_path)

            client.ensure_catalog(
                config.catalog_name, comment="Library catalog for deep UC experiments."
            )
            client.ensure_schema(
                config.catalog_name, config.schema_name, comment="Circulation schema."
            )
            client.register_external_delta_table(
                catalog_name=config.catalog_name,
                schema_name=config.schema_name,
                table_name=config.table_name,
                storage_location=table_path.as_uri(),
                columns=LIBRARY_LOANS_UC_COLUMNS,
                comment="Library loans Delta table.",
            )

            duckdb_engine = DuckDBEngine()
            spark_engine = SparkEngine(java_home=self._java_home)
            deltars_engine = DeltaRsEngine(catalog_client=client)

            rbac_res = MultiPrincipalRbacMatrixExperiment(
                client=client,
                token_issuer=token_issuer,
                endpoint=server.endpoint,
                admin_token=server.admin_token,
                duckdb_engine=duckdb_engine,
                spark_engine=spark_engine,
            ).run(config)

            dml_res = DmlSchemaParityExperiment(
                client=client,
                endpoint=server.endpoint,
                admin_token=server.admin_token,
                duckdb_engine=duckdb_engine,
                spark_engine=spark_engine,
                deltars_engine=deltars_engine,
            ).run(config=config, table_path=table_path, initial_rows=200, appended_rows=50)

        report = UcDeepExperimentReport(rbac_matrix=rbac_res, dml_schema_parity=dml_res)
        if json_out is not None:
            json_out.parent.mkdir(parents=True, exist_ok=True)
            json_out.write_text(report.to_json(), encoding="utf-8")
        return report
