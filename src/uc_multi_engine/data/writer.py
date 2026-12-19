"""Delta Lake table writer backed by delta-rs and PyArrow."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pyarrow as pa
from deltalake import write_deltalake

from uc_multi_engine.domain.models import LibraryLoan

_ARROW_SCHEMA = pa.schema(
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
    ]
)


class DeltaRsTableWriter:
    """Writes LibraryLoan domain records into a local Delta Lake table."""

    def write(self, loans: Sequence[LibraryLoan], destination: Path) -> Path:
        """Overwrite a Delta table at destination and return its absolute path."""
        resolved = destination.resolve()
        resolved.mkdir(parents=True, exist_ok=True)

        arrow_table = pa.table(
            {
                "loan_id": [loan.loan_id for loan in loans],
                "book_title": [loan.book_title for loan in loans],
                "author": [loan.author for loan in loans],
                "genre": [loan.genre for loan in loans],
                "branch": [loan.branch for loan in loans],
                "borrower_id": [loan.borrower_id for loan in loans],
                "loan_date": [loan.loan_date for loan in loans],
                "due_date": [loan.due_date for loan in loans],
                "return_date": [loan.return_date for loan in loans],
                "status": [loan.status for loan in loans],
                "days_borrowed": [loan.days_borrowed for loan in loans],
            },
            schema=_ARROW_SCHEMA,
        )

        write_deltalake(
            str(resolved),
            arrow_table,
            mode="overwrite",
            schema_mode="overwrite",
        )
        return resolved
