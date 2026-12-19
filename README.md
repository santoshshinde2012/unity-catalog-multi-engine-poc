# Unity Catalog OSS: One Table, Multi-Engine POC

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support-FFDD00?logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/santoshshin)

Different teams use different data tools. One analyst loads data into DuckDB, a data engineering team runs PySpark, and a lightweight Python service reads Delta files directly. Once each team keeps its own copy, numbers drift and nobody knows which copy is right or who is allowed to read it.

This proof of concept solves that problem with **Unity Catalog OSS**: one synthetic **library book loans** Delta Lake table (`library.circulation.library_loans`, 200 rows) is registered once in Unity Catalog OSS and queried by **three independent engines** (**DuckDB**, **PySpark**, and **Delta-RS via UC REST**). Every engine returns identical counts and breakdowns, and revoking `SELECT` in Unity Catalog OSS immediately blocks reads.

## What This POC Demonstrates

1. **Single Delta Lake source of truth** — Writes 200 deterministic synthetic library book loans (`loan_id`, `book_title`, `author`, `genre`, `branch`, `borrower_id`, `loan_date`, `due_date`, `return_date`, `status`, `days_borrowed`) once in Delta Lake format.
2. **Central governance in Unity Catalog OSS** — Registers `library.circulation.library_loans` once in Unity Catalog OSS via its REST API.
3. **Three query engines, one identical answer**:
   - **DuckDB** attaches Unity Catalog OSS through the official `uc_catalog` (`unity_catalog`) and `delta` extensions.
   - **PySpark** connects directly to Unity Catalog OSS through `UCSingleCatalog` and `delta-spark`.
   - **Delta-RS (UC REST)** resolves governed table metadata via the Unity Catalog OSS REST API and reads the Delta table via `deltalake`.
4. **Live access control and revocation** — Provisions a test user (`analyst@library.local`) via UC SCIM2, grants `USE CATALOG`, `USE SCHEMA`, and `SELECT`, verifies reads succeed, revokes `SELECT`, and verifies both the UC REST API (`HTTP 403`) and DuckDB reject subsequent reads.

## SOLID Architecture

The codebase is organized cleanly around every SOLID principle:

| Principle | How It Is Applied | Key Files |
| --- | --- | --- |
| **Single Responsibility (SRP)** | Each module has one focused job: immutable domain models, deterministic data generation, Delta persistence, UC REST client, RS512 token signing, one module per query engine, comparison, access verification, orchestration, and CLI. | `src/uc_multi_engine/domain/models.py`, `data/`, `catalog/`, `engines/`, `verification/` |
| **Open/Closed (OCP)** | Adding a new query engine (for example Trino, Daft, or Databricks SQL) requires only a new `QueryEngine` implementation registered in `container.py` — zero changes to the orchestrator or comparator. | `src/uc_multi_engine/engines/`, `container.py` |
| **Liskov Substitution (LSP)** | `DuckDBEngine`, `SparkEngine`, and `DeltaRsEngine` are completely interchangeable behind `QueryEngine` and return the exact same normalized `EngineQueryResult` contract. | `src/uc_multi_engine/engines/*.py` |
| **Interface Segregation (ISP)** | Narrow, role-specific `Protocol` interfaces (`LoanGenerator`, `DeltaTableWriter`, `TableCatalogClient`, `PermissionManager`, `TokenIssuer`, `QueryEngine`, `ResultComparator`) prevent callers from depending on unused methods. | `src/uc_multi_engine/domain/protocols.py` |
| **Dependency Inversion (DIP)** | `MultiEnginePocOrchestrator` and `AccessRevocationVerifier` depend strictly on abstract protocols; concrete implementations are wired in the composition root. | `src/uc_multi_engine/orchestrator.py`, `container.py` |

## Budget and Compute Needs

| Environment | Components Required | Estimated Cost |
| --- | --- | --- |
| **Local OSS (Default)** | Java 17+, Unity Catalog OSS server (local JVM or Docker), Python 3.11+, DuckDB, local PySpark, `deltalake` | **$0 (100% Free & Local)** |
| **Databricks Free Edition (Optional)** | Same Delta table and governance pattern using managed Unity Catalog in a Databricks Free Edition workspace | **$0 (Free Tier)** |

## Prerequisites

- Python 3.11+ and `uv` (or `pip`)
- Java 17+ (`JAVA_HOME` set) for Unity Catalog OSS and local PySpark
- A local Unity Catalog OSS server (either a built checkout of `unitycatalog/unitycatalog` or the official `unitycatalog/unitycatalog` Docker image)

## Quick Start

```bash
# 1. Create the virtual environment and install dependencies
make install

# 2. Run against a managed local Unity Catalog OSS checkout (boots & stops UC automatically)
.venv/bin/uc-poc run --uc-home /path/to/unitycatalog

# Or run against an already-running Unity Catalog OSS server (e.g., Docker on port 8080)
.venv/bin/uc-poc run --endpoint http://127.0.0.1:8080 --skip-access-check
```

## Development Commands

```bash
make test    # Run unit and integration tests with pytest
make lint    # Run ruff lint and formatting checks
make clean   # Remove local generated data, output, and temporary catalog state
```
