"""Clause search in Postgres: exact words, meaning, or both, over the rules in force on a given day."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .clauses import Clause

Embed = Callable[[Sequence[str]], list[list[float]]]
FUSE = 60  # reciprocal rank fusion: a clause near the top of either list beats one in the middle of both

_TABLE = """
CREATE TABLE IF NOT EXISTS clauses (
    company text, document text, number text, section text, body text, starts date, ends date, family text,
    words tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', section), 'A') || setweight(to_tsvector('english', body), 'B')) STORED,
    PRIMARY KEY (company, document, number));
CREATE INDEX IF NOT EXISTS clause_words ON clauses USING gin (words);
"""
_VECTORS = "CREATE EXTENSION IF NOT EXISTS vector; ALTER TABLE clauses ADD COLUMN IF NOT EXISTS vec vector"
_FILTER = """company = ANY(%(companies)s) AND (%(day)s::date IS NULL OR
    ((starts IS NULL OR starts <= %(day)s) AND (ends IS NULL OR ends >= %(day)s)))"""
_WORDS = f"""
WITH q AS (SELECT string_agg(quote_literal(lexeme), ' | ')::tsquery AS any_word FROM unnest(to_tsvector('english', %(query)s)))
SELECT clauses.* FROM clauses, q WHERE {_FILTER} AND words @@ any_word
ORDER BY ts_rank_cd(words, any_word, 1) DESC, company, document, number LIMIT %(k)s"""
_MEANING = f"""
SELECT * FROM clauses WHERE {_FILTER} AND vec IS NOT NULL
ORDER BY vec <=> %(vec)s::vector, company, document, number LIMIT %(k)s"""


@contextmanager
def database(url: str | None = None) -> Iterator[str]:
    """The address in DATABASE_URL, or a private Postgres started for this run and stopped after it."""
    if url := url or os.environ.get("DATABASE_URL"):
        yield url
        return
    import tempfile

    import pixeltable_pgserver as local  # pip install -e '.[dev]'

    with tempfile.TemporaryDirectory() as folder:
        server = local.get_server(Path(folder) / "pg", cleanup_mode="delete")
        try:
            yield server.get_uri()
        finally:
            server.cleanup()


class Index:
    def __init__(self, url: str, embed: Embed | None = None) -> None:
        self.con = psycopg.connect(url, autocommit=True, row_factory=dict_row)
        self.con.execute(_TABLE)
        if embed:  # search by words needs nothing but Postgres
            self.con.execute(_VECTORS)
        self.embed = embed

    def close(self) -> None:
        self.con.close()

    def add(self, company: str, clauses: Iterable[Clause]) -> int:
        """Replaces everything stored for the company, so a withdrawn document cannot linger."""
        rows = list(clauses)
        vectors = self.embed([f"{c.section}. {c.text}" for c in rows]) if self.embed and rows else []
        with self.con.transaction(), self.con.cursor() as cur:
            cur.execute("DELETE FROM clauses WHERE company = %s", (company,))
            cur.executemany(
                "INSERT INTO clauses (company, document, number, section, body, starts, ends, family) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                [(company, c.document, c.number, c.section, c.text, c.starts, c.ends, c.family) for c in rows],
            )
            if vectors:
                cur.executemany(
                    "UPDATE clauses SET vec = %s::vector WHERE company = %s AND document = %s AND number = %s",
                    [(_vector(v), company, c.document, c.number) for c, v in zip(rows, vectors, strict=True)],
                )
        return len(rows)

    def search(
        self, query: str, companies: str | Sequence[str], day: date | None = None, k: int = 8, how: str = "both"
    ) -> list[Clause]:
        """how is words, meaning or both. Without stored vectors, both falls back to words."""
        ask = {"query": query, "companies": [companies] if isinstance(companies, str) else list(companies), "day": day}
        lists = []
        if how in ("words", "both"):
            lists.append(self.con.execute(_WORDS, ask | {"k": max(k, 20)}).fetchall())
        if how in ("meaning", "both") and self.embed:
            vec = _vector(self.embed([query])[0])
            lists.append(self.con.execute(_MEANING, ask | {"k": max(k, 20), "vec": vec}).fetchall())
        score: dict[tuple, float] = {}
        rows: dict[tuple, dict] = {}
        for found in lists:
            for rank, r in enumerate(found, 1):
                key = (r["company"], r["document"], r["number"])
                rows[key] = r
                score[key] = score.get(key, 0) + 1 / (FUSE + rank)
        return [_clause(rows[key]) for key in sorted(rows, key=lambda key: -score[key])[:k]]

    def whole(self, company: str, documents: Iterable[str], sections: Iterable[str] | None = None) -> list[Clause]:
        """Full documents, or full sections of them, in reading order. Rules that say 'stop at the first check
        that decides' cannot be followed from a handful of loose clauses."""
        got = self.con.execute(
            "SELECT * FROM clauses WHERE company=%s AND document=ANY(%s) AND (%s::text[] IS NULL OR section=ANY(%s)) "
            "ORDER BY document, string_to_array(number, '.')::int[]",
            (company, list(documents), sections and list(sections), sections and list(sections)),
        ).fetchall()
        return [_clause(r) for r in got]


def _vector(numbers: Sequence[float]) -> str:
    return str([float(n) for n in numbers])


def _clause(r: dict) -> Clause:
    return Clause(r["document"], r["number"], r["section"], r["body"], r["starts"], r["ends"], r["family"])


def bge_small() -> Embed:
    """A small open embedding model on the CPU. Downloads about 70 MB the first time."""
    from fastembed import TextEmbedding

    model = TextEmbedding("BAAI/bge-small-en-v1.5")
    return lambda texts: [v.tolist() for v in model.embed(list(texts))]
