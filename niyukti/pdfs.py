"""Render policy documents. Clause numbers and figures come from the policy objects."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

TITLE = ParagraphStyle("t", fontName="Times-Bold", fontSize=15, leading=19, spaceAfter=2)
SUB = ParagraphStyle("s", fontName="Times-Italic", fontSize=10, leading=13, spaceAfter=10)
HEAD = ParagraphStyle("h", fontName="Times-Bold", fontSize=11, leading=15, spaceBefore=9)
BODY = ParagraphStyle("b", fontName="Times-Roman", fontSize=10.5, leading=14.5, alignment=TA_LEFT)

Sections = list[tuple[str, list[tuple[str, str]]]]


def write_pdf(path: Path, title: str, subtitle: str, sections: Sections) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flow: list = [Paragraph(title, TITLE), Paragraph(subtitle, SUB)]
    for heading, clauses in sections:
        flow.append(Paragraph(heading, HEAD))
        flow += [Paragraph(f"{number} {text}", BODY) for number, text in clauses]
    flow.append(Spacer(1, 6 * mm))
    SimpleDocTemplate(
        str(path),
        pagesize=A4,
        title=title,
        invariant=1,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    ).build(flow)
