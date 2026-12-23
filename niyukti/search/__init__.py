"""Search over a customer's written rules, by words, by meaning and by date."""

from .clauses import Clause, read_clauses
from .index import Index, database

__all__ = ["Clause", "Index", "database", "read_clauses"]
