"""Fingerprints. Once a split is locked, any change to it is visible to everyone."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

from niyukti.contract import CONTRACT_VERSION


def _content(path: Path) -> bytes:
    """What a file says, ignoring timestamps and compression that differ between machines."""
    if path.suffix == ".db":
        with sqlite3.connect(path) as con:
            return "\n".join(con.iterdump()).encode()
    if path.suffix == ".xlsx":
        rows = load_workbook(path, read_only=True).active.iter_rows(values_only=True)
        return json.dumps([list(r) for r in rows], ensure_ascii=False).encode()
    if path.suffix == ".pdf":
        return " ".join(" ".join(p.extract_text() for p in PdfReader(path).pages).split()).encode()
    return path.read_bytes().replace(b"\r\n", b"\n")


def digest(paths: list[Path], root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.relative_to(root).as_posix().encode() + b"\0" + _content(p) + b"\0")
    return h.hexdigest()


def fingerprint(folder: Path) -> dict[str, object]:
    """Three separate hashes, so a failure says what changed."""
    systems = [p for p in (folder / "systems").rglob("*") if p.is_file()]
    cases = folder / "cases.jsonl"
    return {
        "cases": len(cases.read_text("utf-8").splitlines()),
        "cases_sha256": digest([cases], folder),
        "answers_sha256": digest([folder / "answers.jsonl"], folder),
        "systems_sha256": digest(systems, folder),
    }


def write_lock(path: Path, prints: dict[str, dict]) -> None:
    body = {"contract": CONTRACT_VERSION, "splits": dict(sorted(prints.items()))}
    path.write_text(json.dumps(body, indent=2) + "\n", "utf-8")


def differences(path: Path, prints: dict[str, dict]) -> list[str]:
    locked = json.loads(path.read_text("utf-8"))["splits"]
    out = [f"{k}: not in the lock file" for k in prints if k not in locked]
    out += [
        f"{k}: {field} changed"
        for k, now in prints.items()
        if k in locked
        for field in now
        if now[field] != locked[k].get(field)
    ]
    return out
