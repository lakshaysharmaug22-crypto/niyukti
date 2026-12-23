"""Opens a company's files read-only and gives them one shape: tables and documents."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from email import message_from_bytes, policy
from pathlib import Path
from typing import Any

from defusedxml import ElementTree
from openpyxl import load_workbook
from pypdf import PdfReader


@dataclass(frozen=True)
class Table:
    name: str
    source: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    typed_by_hand: bool = False

    def column(self, name: str) -> list[Any]:
        at = self.columns.index(name)
        return [r[at] for r in self.rows]


@dataclass(frozen=True)
class Document:
    name: str
    title: str
    effective: date | None
    text: str


@dataclass(frozen=True)
class Systems:
    tables: tuple[Table, ...]
    documents: tuple[Document, ...]

    def table(self, name: str) -> Table:
        return next(t for t in self.tables if t.name == name)


def read_database(path: Path) -> list[Table]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        out = []
        for name in names:
            cur = con.execute(f'SELECT * FROM "{name}"')
            out.append(Table(name, path.name, tuple(d[0] for d in cur.description), tuple(cur.fetchall())))
        return out
    finally:
        con.close()


def read_workbook(path: Path) -> list[Table]:
    """People put titles and blank lines above the header, so the header is the first row that is fully filled."""
    book = load_workbook(path, read_only=True, data_only=True)
    out = []
    try:
        for sheet in book.worksheets:
            rows = [tuple(r) for r in sheet.iter_rows(values_only=True)]
            width = max((len(r) for r in rows), default=0)
            head = next((i for i, r in enumerate(rows) if len(r) == width and all(isinstance(v, str) for v in r)), None)
            if head is not None:
                body = tuple(r for r in rows[head + 1 :] if any(v is not None for v in r))
                out.append(Table(sheet.title, path.name, tuple(str(v).strip() for v in rows[head]), body, typed_by_hand=True))
    finally:
        book.close()
    return out


def read_document(path: Path) -> Document:
    lines = "\n".join(p.extract_text() for p in PdfReader(path).pages).splitlines()
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    m = re.search(r"[Ee]ffective (?:from )?(\d{1,2} \w+ \d{4})", text)
    return Document(path.stem, lines[0].strip(), datetime.strptime(m[1], "%d %B %Y").date() if m else None, text)


def read_mail(path: Path) -> Document:
    mail = message_from_bytes(path.read_bytes(), policy=policy.default)
    body = mail.get_body(("plain",))
    sent = mail["Date"].datetime.date() if mail["Date"] else None
    return Document(path.stem, str(mail["Subject"]), sent, re.sub(r"\s+", " ", body.get_content()).strip() if body else "")


def _records(name: str, source: str, rows: list[dict[str, Any]]) -> Table:
    columns = tuple(dict.fromkeys(k for r in rows for k in r))
    return Table(name, source, columns, tuple(tuple(_flat(r.get(c)) for c in columns) for r in rows))


def _flat(value: Any) -> Any:
    return json.dumps(value) if isinstance(value, list | dict) else value


def _cell(text: str) -> Any:
    try:
        return float(text) if "." in text else int(text)
    except ValueError:
        return text


def read_csv(path: Path) -> list[Table]:
    with path.open(encoding="utf-8", newline="") as f:
        return [_records(path.stem, path.name, [{k: _cell(v) for k, v in r.items()} for r in csv.DictReader(f)])]


def read_json(path: Path) -> list[Table]:
    return [_records(name, path.name, rows) for name, rows in json.loads(path.read_text("utf-8")).items() if rows]


def read_xml(path: Path) -> list[Table]:
    rows = [{c.tag.split("}")[-1]: _cell(c.text or "") for c in item} for item in ElementTree.parse(path).getroot()]
    return [_records(path.stem, path.name, rows)] if rows else []


def open_systems(folder: Path) -> Systems:
    tables: list[Table] = []
    documents: list[Document] = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        match path.suffix:
            case ".db":
                tables += read_database(path)
            case ".xlsx":
                tables += read_workbook(path)
            case ".csv":
                tables += read_csv(path)
            case ".json":
                tables += read_json(path)
            case ".xml":
                tables += read_xml(path)
            case ".pdf":
                documents.append(read_document(path))
            case ".eml":
                documents.append(read_mail(path))
            case _:
                raise ValueError(f"no reader for {path.name}")
    return Systems(tuple(tables), tuple(documents))
