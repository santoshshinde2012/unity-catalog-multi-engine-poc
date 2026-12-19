"""Cross-engine result comparator proving identical answers across engines."""

from __future__ import annotations

from collections.abc import Sequence

from uc_multi_engine.domain.models import AgreementReport, EngineQueryResult


class CrossEngineResultComparator:
    """Compares normalized EngineQueryResult objects against the first engine baseline."""

    def compare(self, results: Sequence[EngineQueryResult]) -> AgreementReport:
        """Return an AgreementReport detailing any discrepancy across engines."""
        if len(results) < 2:
            raise ValueError("At least two engine results are required for comparison.")

        baseline = results[0]
        discrepancies: list[str] = []

        for candidate in results[1:]:
            prefix = f"{candidate.engine_name} vs {baseline.engine_name}"
            if candidate.total_loans != baseline.total_loans:
                discrepancies.append(
                    f"{prefix}: total_loans {candidate.total_loans} != {baseline.total_loans}"
                )
            if candidate.active_loans != baseline.active_loans:
                discrepancies.append(
                    f"{prefix}: active_loans {candidate.active_loans} != {baseline.active_loans}"
                )
            if candidate.overdue_loans != baseline.overdue_loans:
                discrepancies.append(
                    f"{prefix}: overdue_loans {candidate.overdue_loans} != {baseline.overdue_loans}"
                )
            if candidate.returned_loans != baseline.returned_loans:
                discrepancies.append(
                    f"{prefix}: returned_loans "
                    f"{candidate.returned_loans} != {baseline.returned_loans}"
                )
            if candidate.branch_summaries != baseline.branch_summaries:
                discrepancies.append(f"{prefix}: branch_summaries differ")
            if candidate.genre_summaries != baseline.genre_summaries:
                discrepancies.append(f"{prefix}: genre_summaries differ")

        return AgreementReport(
            all_match=len(discrepancies) == 0,
            baseline_engine=baseline.engine_name,
            compared_engines=tuple(r.engine_name for r in results[1:]),
            discrepancies=tuple(discrepancies),
        )
