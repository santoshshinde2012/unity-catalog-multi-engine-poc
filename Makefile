.PHONY: install lint format test run clean

PYTHON ?= .venv/bin/python
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff

install:
	uv venv .venv
	uv pip install --python .venv/bin/python -e ".[dev]"

lint:
	$(RUFF) check .
	$(RUFF) format --check .

format:
	$(RUFF) format .
	$(RUFF) check --fix .

test:
	$(PYTEST) -q

run:
	$(PYTHON) -m uc_multi_engine.cli run

clean:
	rm -rf data output uc-data derby.log metastore_db spark-warehouse .pytest_cache .ruff_cache
