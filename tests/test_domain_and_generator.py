"""Tests for deterministic library loan generation and domain invariants."""

from __future__ import annotations

import pytest

from uc_multi_engine.data.generator import (
    LIBRARY_LOANS_UC_COLUMNS,
    DeterministicLibraryLoanGenerator,
)


def test_generator_is_deterministic() -> None:
    gen_a = DeterministicLibraryLoanGenerator(seed=42)
    gen_b = DeterministicLibraryLoanGenerator(seed=42)
    assert gen_a.generate(200) == gen_b.generate(200)


def test_generator_produces_valid_statuses_and_dates() -> None:
    loans = DeterministicLibraryLoanGenerator(seed=42).generate(200)
    assert len(loans) == 200

    statuses = {loan.status for loan in loans}
    assert statuses == {"returned", "active", "overdue"}

    for loan in loans:
        assert loan.due_date > loan.loan_date
        assert loan.days_borrowed >= 1
        if loan.status == "returned":
            assert loan.return_date is not None
        else:
            assert loan.return_date is None


def test_generator_rejects_non_positive_count() -> None:
    gen = DeterministicLibraryLoanGenerator(seed=42)
    with pytest.raises(ValueError, match="positive"):
        gen.generate(0)


def test_uc_columns_match_expected_schema_positions() -> None:
    positions = [col["position"] for col in LIBRARY_LOANS_UC_COLUMNS]
    assert positions == list(range(11))
