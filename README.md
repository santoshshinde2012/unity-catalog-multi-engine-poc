# Unity Catalog OSS: One Table, Multi-Engine

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](pyproject.toml)
[![Unity Catalog OSS](https://img.shields.io/badge/Unity%20Catalog%20OSS-0.8.0-FF3621)](https://github.com/unitycatalog/unitycatalog)
[![Delta Lake](https://img.shields.io/badge/Delta%20Lake-table%20format-00ADD4)](https://delta.io/)

Register **one** Delta Lake table in **Unity Catalog OSS** and read it from **three independent engines** (DuckDB, PySpark, and Delta-RS). Every engine returns the same answer, and revoking `SELECT` in Unity Catalog blocks the next read.

The example is deliberately simple: a small public library with **200 synthetic book loans** stored in `library.circulation.library_loans`.

## The Problem

- **Copies drift.** When each team keeps its own extract of the same data, the numbers slowly stop matching and nobody knows which one is right.
- **Permissions get repeated.** Access rules are often set again in every tool, so one tool can still allow a read that another tool blocks.
- **One catalog fixes both.** With Unity Catalog OSS, the table is registered once. Every engine looks up the same table, and one permission change applies to all of them.

This POC shows that idea end to end on a laptop, with no cloud account and no paid service.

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

## Prerequisites and Local Setup

| Requirement | Needed for | Notes |
| --- | --- | --- |
| Python 3.11 or newer | Everything | |
| [uv](https://docs.astral.sh/uv/) | `make setup` | Or use plain `python3 -m venv` and `pip` |
| Java 17 or newer | Unity Catalog OSS and local PySpark | `JAVA_HOME` is detected from the environment or `~/opt/java` |
| Unity Catalog OSS v0.8.0 built locally | Managed local server | Build it with `scripts/bootstrap_uc.sh` (needs `git` and downloads sbt dependencies on first build) |
| make | Convenience targets | Every target also has a direct command listed below |

From a fresh clone:

```bash
git clone https://github.com/santoshshinde2012/unity-catalog-multi-engine-poc.git
cd unity-catalog-multi-engine-poc
make setup

# Build Unity Catalog OSS once (installs to ~/opt/unitycatalog by default)
scripts/bootstrap_uc.sh
```

The end-to-end runner finds Unity Catalog OSS automatically through `UC_HOME`, `~/opt/unitycatalog*`, `/opt/unitycatalog*`, or a `unitycatalog*` folder inside the repository. To point at another location:

```bash
export UC_HOME=/path/to/unitycatalog
```

---

## Run End to End Locally

One command starts an isolated local Unity Catalog OSS server with authorization enabled, runs the three-engine parity check and the access-revocation check, runs the four-principal Casbin RBAC matrix and the Delta schema-evolution parity check, and then stops the server:

```bash
make all
# same as: .venv/bin/python scripts/run_all.py
```

Verified summary output (exit code `0`):

```text
================================================================
Unity Catalog OSS Multi-Engine — End-to-End Summary [PASS]
================================================================
  Core 3-engine parity : PASS (3 engines agreed)
  Core revoke 403 check: PASS
  Casbin RBAC matrix   : 12/12 principal/engine cells matched
  Delta schema parity  : PASS (250 rows, Delta v1, late_fee_usd)
  Elapsed time         : 78.98s
  Deep verification    : output/deep_verification.json
================================================================
```

Elapsed time varies by machine, and the first PySpark start downloads the Unity Catalog Spark connector if it is not cached yet.

### Individual steps

| Command | Direct equivalent | What it does |
| --- | --- | --- |
| `make run` | `.venv/bin/uc-poc run` | Core run: finds the local Unity Catalog OSS build, boots a managed server with authorization enabled, checks three-engine parity and access revocation, writes `output/run-summary.json`, and stops the server |
| `make benchmark` | same as `make all` | Runs the full end-to-end suite, including the RBAC matrix and schema-evolution parity |
| `make test` | `.venv/bin/pytest -q` | Test suite (13 tests) |
| `make lint` | `ruff check .` and `ruff format --check .` | Lint and format check |
| `make clean` | `rm -rf data output uc-data ...` | Removes generated tables, reports, local catalog state, and caches |

The core run exits with `0` on success, `2` if the engines disagree, and `3` if the access check fails.

By default, `uc-poc run` starts its own managed server from the local Unity Catalog OSS build. To use a Unity Catalog OSS server that is already running, pass `--endpoint`:

```bash
.venv/bin/uc-poc run --endpoint http://127.0.0.1:8080 --skip-access-check
```

Useful options: `--rows` (default `200`), `--port` (default `18080` for the managed server), `--skip-spark`, `--java-home`, and `--output-json`. For the end-to-end runner: `--uc-home`, `--java-home`, `--port` (default `18080`), and `--deep-port` (default `18088`).

---

## Live Verified Snapshots

All snapshots are rendered from the real terminal output of a live end-to-end run against Unity Catalog OSS v0.8.0 with `server.authorization=enable`. The storage location is shown relative to the repository.

### Three engines, one identical answer

![DuckDB, PySpark, and Delta-RS return identical loan counts and breakdowns for library.circulation.library_loans](docs/images/01-multi-engine-agreement.png)

DuckDB 2.0.1, PySpark 4.3.0, and Delta-RS 1.7.0 each read the same governed table and report **200 total**, **42 active**, **36 overdue**, and **122 returned** loans, with matching branch and genre breakdowns.

### Access revoked, reads blocked

![After SELECT is revoked, Unity Catalog returns HTTP 403 and DuckDB fails with a catalog error](docs/images/02-access-revocation-403.png)

The test user `analyst@library.local` reads all **200** rows while `SELECT` is granted. After `SELECT` is revoked, the Unity Catalog REST API answers **HTTP 403** and DuckDB fails with a `CatalogException`.

### Four principals, one permission answer on every surface

![Live 4-principal Casbin RBAC verification across the Unity Catalog REST API, DuckDB and PySpark, with 12 of 12 cells matched](docs/images/03-casbin-rbac-matrix.png)

Live `python scripts/run_all.py --rbac-matrix` output with Casbin authorization enabled. Four principal states are checked on three surfaces (REST API, DuckDB, and PySpark), and all **12/12** cells match the expected decision. `admin` and `analyst@library.local` with `SELECT` granted are allowed (**HTTP 200**). `analyst@library.local` after `SELECT` is revoked and the unauthorized `viewer@external.local` are denied (**HTTP 403**) on every surface.

### Delta schema evolution, same answer from all three engines

![Post-evolution agreement of DuckDB, Delta-RS and PySpark on 250 loans after late_fee_usd is added at Delta version 1](docs/images/04-delta-schema-evolution-parity.png)

Live `python scripts/run_all.py --delta-schema-parity` output after 50 loans with the new `late_fee_usd` column are appended at Delta protocol version **v1**. DuckDB, Delta-RS, and PySpark each report **250** total loans, the evolved `late_fee_usd` column, **200** historical `NULL` rows, **50** populated fees, and total late fees of **USD 25.00**, with **0** discrepancies.

---

## Verified Run Results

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

## Verified Local Benchmarks and Trade-Offs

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

---

## SOLID Architecture

| Principle | How it is applied | Where |
| --- | --- | --- |
| **Single Responsibility** | Each module does one job: domain values, loan generation, Delta writing, Unity Catalog REST calls, token signing, local server lifecycle, one module per engine, result comparison, access verification, orchestration, and the CLI. | `domain/models.py`, `data/generator.py`, `data/writer.py`, `catalog/client.py`, `catalog/tokens.py`, `catalog/server.py`, `engines/*.py`, `verification/*.py`, `orchestrator.py`, `cli.py` |
| **Open/Closed** | A new engine (for example Trino or Daft) is added as a new `QueryEngine` class and wired in the composition root. The orchestrator and comparator stay unchanged. | `engines/`, `container.py` |
| **Liskov Substitution** | `DuckDBEngine`, `SparkEngine`, and `DeltaRsEngine` can replace each other behind `QueryEngine` and all return the same `EngineQueryResult` shape. | `engines/duckdb_engine.py`, `engines/spark_engine.py`, `engines/deltars_engine.py` |
| **Interface Segregation** | Small `Protocol` interfaces, one per role: `LoanGenerator`, `DeltaTableWriter`, `TableCatalogClient`, `PermissionManager`, `TokenIssuer`, `QueryEngine`, `ResultComparator`. | `domain/protocols.py` |
| **Dependency Inversion** | The orchestrator and access verifier depend only on protocols. Concrete classes are created in one place. | `orchestrator.py`, `verification/access_verifier.py`, `container.py` |

---

## Budget and Compute Requirements

| Item | What is needed | Cost |
| --- | --- | --- |
| Compute | One laptop or small VM with 4 CPU cores and 8 GB RAM | USD 0 |
| Unity Catalog OSS | Local server built from source, started and stopped by the POC | USD 0 (open source) |
| Query engines | DuckDB, local PySpark, and Delta-RS installed as Python packages | USD 0 (open source) |
| Storage | About 1 MB for the Delta table and local catalog database | USD 0 |
| Cloud services | None required | USD 0 |

---

## Data and Privacy

All data is synthetic and generated with a fixed seed. The only user in the access check is the fictional `analyst@library.local`. No real people, credentials, or external services are involved.

---

## Repository Structure

```text
.
├── .github/FUNDING.yml              GitHub Sponsors and Buy Me a Coffee links
├── .gitignore                       Ignored local environments, outputs, and caches
├── README.md                        This guide
├── Makefile                         Local setup, run, test, and clean targets
├── pyproject.toml                   Project metadata and dependencies
├── scripts/
│   ├── bootstrap_uc.sh              Clones and builds Unity Catalog OSS v0.8.0
│   └── run_all.py                   Single-command end-to-end runner
├── docs/images/                     Four snapshots from the live verified run
│   ├── 01-multi-engine-agreement.png
│   ├── 02-access-revocation-403.png
│   ├── 03-casbin-rbac-matrix.png
│   └── 04-delta-schema-evolution-parity.png
├── src/uc_multi_engine/
│   ├── cli.py                       uc-poc command-line entry point
│   ├── container.py                 Composition root
│   ├── e2e.py                       End-to-end orchestration and summary
│   ├── orchestrator.py              Core multi-engine flow
│   ├── catalog/                     Unity Catalog REST client, token signing, local server manager
│   ├── data/                        Deterministic loan generator and Delta writer
│   ├── domain/                      Immutable models and Protocol interfaces
│   ├── engines/                     DuckDB, Delta-RS, and PySpark query engines
│   ├── experiments/                 RBAC matrix and schema-evolution verification
│   └── verification/                Cross-engine comparator and access-revocation verifier
└── tests/                           Unit, integration, and deep verification tests
```

---

## Local Troubleshooting and Cleanup

| Issue | What to do |
| --- | --- |
| Start from a clean state | `make clean` removes `data/`, `output/`, `uc-data/`, Spark and Derby folders, and caches |
| Unity Catalog OSS not found | Run `scripts/bootstrap_uc.sh`, or set `UC_HOME=/path/to/unitycatalog` |
| Java not found | Install Java 17 or newer and set `JAVA_HOME` |
| Port `18080` or `18088` already in use | Run `.venv/bin/python scripts/run_all.py --port 18180 --deep-port 18188` |
| Check for leftover servers | `pgrep -fl unitycatalog` should print nothing after a run finishes |
| First run is slow | The Spark connector download happens once and is cached afterwards |

---

## Support

If this POC is useful, you can support the work on [Buy Me a Coffee](https://buymeacoffee.com/santoshshin) or through [GitHub Sponsors](https://github.com/sponsors/santoshshinde2012).
