"""Deterministic synthetic library book loan dataset generator."""

from __future__ import annotations

import random
from datetime import date, timedelta

from uc_multi_engine.domain.models import LibraryLoan

_CATALOG_BOOKS: tuple[tuple[str, str, str], ...] = (
    ("Designing Data-Intensive Applications", "Martin Kleppmann", "Technology"),
    ("Fundamentals of Data Engineering", "Joe Reis", "Technology"),
    ("Clean Architecture", "Robert C. Martin", "Technology"),
    ("The Pragmatic Programmer", "David Thomas", "Technology"),
    ("Dune", "Frank Herbert", "Science Fiction"),
    ("Project Hail Mary", "Andy Weir", "Science Fiction"),
    ("The Left Hand of Darkness", "Ursula K. Le Guin", "Science Fiction"),
    ("Neuromancer", "William Gibson", "Science Fiction"),
    ("Sapiens", "Yuval Noah Harari", "History"),
    ("The Silk Roads", "Peter Frankopan", "History"),
    ("Guns, Germs, and Steel", "Jared Diamond", "History"),
    ("The Wright Brothers", "David McCullough", "History"),
    ("Thinking, Fast and Slow", "Daniel Kahneman", "Non-Fiction"),
    ("Atomic Habits", "James Clear", "Non-Fiction"),
    ("The Design of Everyday Things", "Don Norman", "Non-Fiction"),
    ("Range", "David Epstein", "Non-Fiction"),
    ("The Name of the Rose", "Umberto Eco", "Mystery"),
    ("The Girl with the Dragon Tattoo", "Stieg Larsson", "Mystery"),
    ("Gone Girl", "Gillian Flynn", "Mystery"),
    ("The Thursday Murder Club", "Richard Osman", "Mystery"),
)

_BRANCHES: tuple[str, ...] = (
    "Central Library",
    "Eastside Branch",
    "Northgate Branch",
    "Riverside Branch",
)

LIBRARY_LOANS_UC_COLUMNS: tuple[dict[str, object], ...] = (
    {
        "name": "loan_id",
        "type_text": "bigint",
        "type_json": '{"name":"loan_id","type":"long","nullable":false,"metadata":{}}',
        "type_name": "LONG",
        "position": 0,
        "nullable": False,
    },
    {
        "name": "book_title",
        "type_text": "string",
        "type_json": '{"name":"book_title","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 1,
        "nullable": False,
    },
    {
        "name": "author",
        "type_text": "string",
        "type_json": '{"name":"author","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 2,
        "nullable": False,
    },
    {
        "name": "genre",
        "type_text": "string",
        "type_json": '{"name":"genre","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 3,
        "nullable": False,
    },
    {
        "name": "branch",
        "type_text": "string",
        "type_json": '{"name":"branch","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 4,
        "nullable": False,
    },
    {
        "name": "borrower_id",
        "type_text": "string",
        "type_json": '{"name":"borrower_id","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 5,
        "nullable": False,
    },
    {
        "name": "loan_date",
        "type_text": "date",
        "type_json": '{"name":"loan_date","type":"date","nullable":false,"metadata":{}}',
        "type_name": "DATE",
        "position": 6,
        "nullable": False,
    },
    {
        "name": "due_date",
        "type_text": "date",
        "type_json": '{"name":"due_date","type":"date","nullable":false,"metadata":{}}',
        "type_name": "DATE",
        "position": 7,
        "nullable": False,
    },
    {
        "name": "return_date",
        "type_text": "date",
        "type_json": '{"name":"return_date","type":"date","nullable":true,"metadata":{}}',
        "type_name": "DATE",
        "position": 8,
        "nullable": True,
    },
    {
        "name": "status",
        "type_text": "string",
        "type_json": '{"name":"status","type":"string","nullable":false,"metadata":{}}',
        "type_name": "STRING",
        "position": 9,
        "nullable": False,
    },
    {
        "name": "days_borrowed",
        "type_text": "int",
        "type_json": '{"name":"days_borrowed","type":"integer","nullable":false,"metadata":{}}',
        "type_name": "INT",
        "position": 10,
        "nullable": False,
    },
)


class DeterministicLibraryLoanGenerator:
    """Generates a reproducible set of synthetic library book loans."""

    def __init__(self, seed: int = 42, reference_date: date | None = None) -> None:
        self._seed = seed
        self._reference_date = reference_date or date.fromordinal(730120)

    def generate(self, count: int = 200) -> tuple[LibraryLoan, ...]:
        """Generate count synthetic loans spanning returned, active, and overdue states."""
        if count <= 0:
            raise ValueError("count must be positive")

        rng = random.Random(self._seed)
        loans: list[LibraryLoan] = []

        for loan_id in range(1, count + 1):
            title, author, genre = rng.choice(_CATALOG_BOOKS)
            branch = rng.choice(_BRANCHES)
            borrower_id = f"MEM-{rng.randint(1001, 1080)}"
            loan_period = 14

            bucket = rng.random()
            if bucket < 0.62:
                days_ago = rng.randint(15, 75)
                loan_date = self._reference_date - timedelta(days=days_ago)
                due_date = loan_date + timedelta(days=loan_period)
                days_borrowed = rng.randint(3, 18)
                return_date: date | None = loan_date + timedelta(days=days_borrowed)
                if return_date > self._reference_date:
                    return_date = self._reference_date
                    days_borrowed = (return_date - loan_date).days
                status = "returned"
            elif bucket < 0.84:
                days_ago = rng.randint(1, loan_period - 1)
                loan_date = self._reference_date - timedelta(days=days_ago)
                due_date = loan_date + timedelta(days=loan_period)
                return_date = None
                days_borrowed = days_ago
                status = "active"
            else:
                days_ago = rng.randint(loan_period + 1, loan_period + 25)
                loan_date = self._reference_date - timedelta(days=days_ago)
                due_date = loan_date + timedelta(days=loan_period)
                return_date = None
                days_borrowed = days_ago
                status = "overdue"

            loans.append(
                LibraryLoan(
                    loan_id=loan_id,
                    book_title=title,
                    author=author,
                    genre=genre,
                    branch=branch,
                    borrower_id=borrower_id,
                    loan_date=loan_date,
                    due_date=due_date,
                    return_date=return_date,
                    status=status,
                    days_borrowed=days_borrowed,
                )
            )

        return tuple(loans)
