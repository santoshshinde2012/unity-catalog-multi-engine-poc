"""Tests for CrossEngineResultComparator."""

from __future__ import annotations

import pytest

from uc_multi_engine.domain.models import BranchSummary, EngineQueryResult, GenreSummary
from uc_multi_engine.verification.comparator import CrossEngineResultComparator


def _sample_result(
    engine_name: str,
    *,
    total: int = 200,
    overdue: int = 30,
) -> EngineQueryResult:
    return EngineQueryResult(
        engine_name=engine_name,
        table_full_name="library.circulation.library_loans",
        total_loans=total,
        active_loans=40,
        overdue_loans=overdue,
        returned_loans=130,
        branch_summaries=(BranchSummary("Central Library", total, 40, overdue, 130),),
        genre_summaries=(GenreSummary("Technology", total, overdue),),
        elapsed_ms=12.5,
    )


def test_comparator_passes_for_identical_engines() -> None:
    comparator = CrossEngineResultComparator()
    report = comparator.compare(
        [
            _sample_result("DuckDB"),
            _sample_result("PySpark"),
            _sample_result("Delta-RS"),
        ]
    )
    assert report.all_match is True
    assert report.baseline_engine == "DuckDB"
    assert report.compared_engines == ("PySpark", "Delta-RS")
    assert report.discrepancies == ()


def test_comparator_detects_mismatched_totals() -> None:
    comparator = CrossEngineResultComparator()
    report = comparator.compare(
        [
            _sample_result("DuckDB", total=200, overdue=30),
            _sample_result("PySpark", total=199, overdue=29),
        ]
    )
    assert report.all_match is False
    assert any("total_loans" in d for d in report.discrepancies)
    assert any("overdue_loans" in d for d in report.discrepancies)


def test_comparator_requires_at_least_two_results() -> None:
    comparator = CrossEngineResultComparator()
    with pytest.raises(ValueError, match="At least two"):
        comparator.compare([_sample_result("DuckDB")])
