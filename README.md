# Unity Catalog OSS: One Table, Multi-Engine

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Unity Catalog OSS](https://img.shields.io/badge/Unity%20Catalog%20OSS-0.8.0-FF3621)](https://github.com/unitycatalog/unitycatalog)
[![Delta Lake](https://img.shields.io/badge/Delta%20Lake-table%20format-00ADD4)](https://delta.io/)

Register **one** Delta Lake table in **Unity Catalog OSS** and read it from **three independent engines** (DuckDB, PySpark, and Delta-RS). Every engine returns the same answer, and revoking `SELECT` in Unity Catalog blocks the next read.

The example is deliberately simple: a small public library with **200 synthetic book loans** stored in `library.circulation.library_loans`.

---

## Architecture

```mermaid
flowchart LR
    G["Synthetic loan generator<br/>200 library loans"] --> D[("Delta Lake table<br/>data/library_loans")]
    D -. registered as .-> UC

    subgraph UC["Unity Catalog OSS v0.8.0 (Casbin RBAC)"]
        T["library.circulation.library_loans<br/>table metadata + grants"]
    end

    T -- "uc_catalog + delta extensions" --> DK["DuckDB 2.0.1"]
    T -- "UCSingleCatalog + delta-spark" --> SP["PySpark 4.3.0"]
    T -- "UC REST metadata lookup" --> DR["Delta-RS 1.7.0"]

    DK --> C{"Result comparator"}
    SP --> C
    DR --> C
    C --> R["Agreement report<br/>200 / 42 / 36 / 122"]

    A["Access check<br/>SCIM2 user + grants"] -- "grant then revoke SELECT" --> T
    T -- "HTTP 403 after revoke" --> A
```

1. The generator writes 200 deterministic library loans once, as a Delta Lake table.
2. Unity Catalog OSS registers that table as `library.circulation.library_loans` and owns its permissions.
3. DuckDB, PySpark, and Delta-RS each resolve the table through Unity Catalog and compute the same loan summary.
4. A comparator checks that all three results are identical.
5. A separate access check grants `SELECT` to a test user, confirms the read works, revokes `SELECT`, and confirms the read is denied.

---

## Live Verified Snapshots

Both snapshots are rendered from the real terminal output of a live end-to-end run against Unity Catalog OSS v0.8.0 with `server.authorization=enable`. The storage location is shown relative to the repository.

### Three engines, one identical answer

![DuckDB, PySpark, and Delta-RS return identical loan counts and breakdowns for library.circulation.library_loans](docs/images/01-multi-engine-agreement.png)

DuckDB 2.0.1, PySpark 4.3.0, and Delta-RS 1.7.0 each read the same governed table and report **200 total**, **42 active**, **36 overdue**, and **122 returned** loans, with matching branch and genre breakdowns.

### Access revoked, reads blocked

![After SELECT is revoked, Unity Catalog returns HTTP 403 and DuckDB fails with a catalog error](docs/images/02-access-revocation-403.png)

The test user `analyst@library.local` reads all **200** rows while `SELECT` is granted. After `SELECT` is revoked, the Unity Catalog REST API answers **HTTP 403** and DuckDB fails with a `CatalogException`.

---

## Why This Matters

- **Copies drift.** When each team keeps its own extract of the same data, the numbers slowly stop matching and nobody knows which one is right.
- **Permissions get repeated.** Access rules are often set again in every tool, so one tool can still allow a read that another tool blocks.
- **One catalog fixes both.** With Unity Catalog OSS, the table is registered once. Every engine looks up the same table, and one permission change applies to all of them.

This POC shows that idea end to end on a laptop, with no cloud account and no paid service.

---

## What the Run Verifies

| Check | Expected | Verified result |
| --- | --- | --- |
| Rows written to Delta Lake | 200 | 200 |
| DuckDB 2.0.1 (total / active / overdue / returned) | 200 / 42 / 36 / 122 | 200 / 42 / 36 / 122 |
| PySpark 4.3.0 (total / active / overdue / returned) | 200 / 42 / 36 / 122 | 200 / 42 / 36 / 122 |
| Delta-RS 1.7.0 (total / active / overdue / returned) | 200 / 42 / 36 / 122 | 200 / 42 / 36 / 122 |
| Branch and genre breakdowns | Identical across engines | Identical across engines |
| Read with `SELECT` granted | Succeeds | 200 rows read |
| Unity Catalog REST after `SELECT` revoked | Denied | HTTP 403 |
| DuckDB read after `SELECT` revoked | Denied | `CatalogException` |

---

## SOLID Architecture

| Principle | How it is applied | Where |
| --- | --- | --- |
| **Single Responsibility** | Each module does one job: domain values, loan generation, Delta writing, Unity Catalog REST calls, token signing, local server lifecycle, one module per engine, result comparison, access verification, orchestration, and the CLI. | `domain/models.py`, `data/generator.py`, `data/writer.py`, `catalog/client.py`, `catalog/tokens.py`, `catalog/server.py`, `engines/*.py`, `verification/*.py`, `orchestrator.py`, `cli.py` |
| **Open/Closed** | A new engine (for example Trino or Daft) is added as a new `QueryEngine` class and wired in the composition root. The orchestrator and comparator stay unchanged. | `engines/`, `container.py` |
| **Liskov Substitution** | `DuckDBEngine`, `SparkEngine`, and `DeltaRsEngine` can replace each other behind `QueryEngine` and all return the same `EngineQueryResult` shape. | `engines/duckdb_engine.py`, `engines/spark_engine.py`, `engines/deltars_engine.py` |
| **Interface Segregation** | Small `Protocol` interfaces, one per role: `LoanGenerator`, `DeltaTableWriter`, `TableCatalogClient`, `PermissionManager`, `TokenIssuer`, `QueryEngine`, `ResultComparator`. | `domain/protocols.py` |
| **Dependency Inversion** | The orchestrator and access verifier depend only on protocols. Concrete classes are created in one place. | `orchestrator.py`, `verification/access_verifier.py`, `container.py` |

### Project Layout

```text
.
├── src/uc_multi_engine/
│   ├── domain/          # Immutable models and Protocol interfaces
│   ├── data/            # Deterministic loan generator and Delta writer
│   ├── catalog/         # Unity Catalog REST client, token signing, local server manager
│   ├── engines/         # DuckDB, PySpark, and Delta-RS query engines
│   ├── verification/    # Cross-engine comparator and access-revocation verifier
│   ├── orchestrator.py  # End-to-end flow
│   ├── container.py     # Composition root
│   └── cli.py           # uc-poc command-line entrypoint
├── tests/               # Unit and integration tests
├── docs/images/         # Snapshots from the live verified run
├── .github/FUNDING.yml
├── Makefile
└── pyproject.toml
```

---

## Quickstart

### Prerequisites

- Python 3.11 or newer, and [`uv`](https://docs.astral.sh/uv/) (or `pip`)
- Java 17 or newer, with `JAVA_HOME` set (needed by Unity Catalog OSS and local PySpark)
- A local build of [Unity Catalog OSS](https://github.com/unitycatalog/unitycatalog) v0.8.0

### Install

```bash
git clone https://github.com/santoshshinde2012/unity-catalog-multi-engine-poc.git
cd unity-catalog-multi-engine-poc
make setup
# Run complete end-to-end verification (UC OSS lifecycle, 3-engine parity, RBAC matrix & Delta schema evolution):
make all
# (If UC OSS is not yet built locally, run: scripts/bootstrap_uc.sh)
```

### Test and lint

```bash
make test    # pytest
make lint    # ruff check and ruff format --check
```

### Run end to end

```bash
# Boots a local Unity Catalog OSS server with authorization enabled,
# runs all three engines and the access-revocation check, then stops the server.
.venv/bin/uc-poc run --uc-home /path/to/unitycatalog
```

The run prints the summary shown in the snapshots and writes a JSON report to `output/run-summary.json`. It exits with `0` on success, `2` if the engines disagree, and `3` if the access check fails.

To use a Unity Catalog OSS server that is already running:

```bash
.venv/bin/uc-poc run --endpoint http://127.0.0.1:8080 --skip-access-check
```

Useful options: `--rows` (default `200`), `--port` (default `18080` for the managed server), `--skip-spark`, `--java-home`, and `--output-json`.

### Clean up

```bash
make clean   # removes generated data, output, and local catalog state
```

---

## Budget and Compute Needs

| Item | What is needed | Cost |
| --- | --- | --- |
| Compute | One laptop or small VM with 4 CPU cores and 8 GB RAM | No extra cost |
| Unity Catalog OSS | Local server built from source, started and stopped by the POC | Free (open source) |
| Query engines | DuckDB, local PySpark, and Delta-RS installed as Python packages | Free (open source) |
| Storage | About 1 MB for the Delta table and local catalog database | No extra cost |
| Cloud services | None required | $0 |

---

## Data and Privacy

All data is synthetic and generated with a fixed seed. The only user in the access check is the fictional `analyst@library.local`. No real people, credentials, or external services are involved.

## Verified Multi-Principal RBAC Matrix & DML Schema-Evolution Parity

All results below were measured live against an isolated Unity Catalog OSS v0.8.0 server with Casbin RBAC authorization enabled.

### Multi-Principal Casbin RBAC Matrix (12/12 Cells Verified Live)

| Principal | Role State | Expected | REST API | DuckDB | PySpark | Rows Returned |
| --- | --- | --- | --- | --- | --- | --- |
| `admin` | Metastore admin | ALLOW | `200` ALLOW | ALLOW | ALLOW | 200 / 200 |
| `analyst@library.local` | Granted `USE` + `SELECT` | ALLOW | `200` ALLOW | ALLOW | ALLOW | 200 / 200 |
| `analyst@library.local` | Revoked `SELECT` | DENY | `403` DENY | DENY | DENY | — |
| `viewer@external.local` | Unauthorized (0 grants) | DENY | `403` DENY | DENY | DENY | — |

### Delta Append + Schema Evolution Parity (`late_fee_usd`, Delta Version 1)

After appending 50 new loans with a new nullable `late_fee_usd` column (`schema_mode="merge"`), all three engines independently agreed on every metric with **0 discrepancies**:

| Engine | Total Loans | `late_fee_usd` Present | Historical `NULL` Rows | Populated New Rows | Total Late Fees |
| --- | ---: | --- | ---: | ---: | ---: |
| DuckDB | 250 | Yes | 200 | 50 | $25.00 |
| Delta-RS | 250 | Yes | 200 | 50 | $25.00 |
| PySpark | 250 | Yes | 200 | 50 | $25.00 |

### Unity Catalog OSS vs Managed Databricks Unity Catalog

- **Shared core:** Three-level namespace (`catalog.schema.table`), external/managed Delta tables, Iceberg REST Catalog API, Casbin/grant-based table privileges, and multi-engine interoperability (DuckDB, PySpark, Delta-RS, Trino).
- **Managed-only capabilities:** Automatic column-level lineage capture, built-in audit system tables, ABAC row filters and column masks, governed tags/classification, Lakehouse Monitoring, and turnkey cloud credential vending without custom server operations.

### How to Run the Deep Verification Suite

```bash
python -c "
from pathlib import Path
from uc_multi_engine.experiments.deep_verification import UcDeepExperimentSuite
report = UcDeepExperimentSuite(
    uc_home=Path('/home/box/opt/unitycatalog-0.8.0'),
    work_dir=Path('output/deep_verification_run'),
    port=18088,
    java_home=Path('/home/box/opt/java'),
).run_all(Path('output/deep_verification.json'))
print(report.to_json())
"
pytest -q
```

## Support

If this POC is useful, you can support the work on [Buy Me a Coffee](https://buymeacoffee.com/santoshshin).
