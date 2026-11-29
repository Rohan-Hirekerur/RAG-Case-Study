"""Tables as data, and the text formats a table can be rendered into.

Parsers that recover a table's grid store it on the element (``Element.table``), so the
table-format transform can re-render the same table as Markdown, HTML, flattened text or one
sentence per row, and the UI can draw it as a grid.
"""

from __future__ import annotations

import html
from typing import Literal

from pydantic import BaseModel, Field

TableFormat = Literal["markdown", "html", "flattened", "row_sentences"]


class TableData(BaseModel):
    rows: list[list[str]] = Field(description="Cell text, row by row; merged cells repeat")
    header_rows: int = Field(1, ge=0, description="How many leading rows are column headers")

    @property
    def n_rows(self) -> int:
        return len(self.rows)

    @property
    def n_cols(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def padded(self) -> list[list[str]]:
        width = self.n_cols
        return [[_cell(c) for c in row] + [""] * (width - len(row)) for row in self.rows]


def _cell(text: str | None) -> str:
    return " ".join((text or "").split())


def _column_labels(table: TableData) -> list[str]:
    """One label per column, joining multi-row headers ("FY2025 Revenue")."""
    rows = table.padded()
    labels = []
    for col in range(table.n_cols):
        parts: list[str] = []
        for row in rows[: table.header_rows]:
            if row[col] and row[col] not in parts:
                parts.append(row[col])
        labels.append(" ".join(parts) or f"Column {col + 1}")
    return labels


def to_markdown(table: TableData) -> str:
    rows = table.padded()
    if not rows:
        return ""
    escape = lambda s: s.replace("|", "\\|")  # noqa: E731
    header_count = max(table.header_rows, 1)
    if table.header_rows == 0:
        head = [f"Column {i + 1}" for i in range(table.n_cols)]
        body = rows
    else:
        head = _column_labels(table)
        body = rows[header_count:]
    lines = ["| " + " | ".join(escape(c) for c in head) + " |"]
    lines.append("|" + "|".join(" --- " for _ in head) + "|")
    lines += ["| " + " | ".join(escape(c) for c in row) + " |" for row in body]
    return "\n".join(lines)


def to_html(table: TableData) -> str:
    rows = table.padded()
    out = ["<table>"]
    for index, row in enumerate(rows):
        tag = "th" if index < table.header_rows else "td"
        cells = "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in row)
        out.append(f"<tr>{cells}</tr>")
    out.append("</table>")
    return "\n".join(out)


def to_flattened(table: TableData) -> str:
    """Cells separated by spaces, one row per line: roughly what a text-layer parser sees."""
    return "\n".join(" ".join(c for c in row if c) for row in table.padded())


def to_row_sentences(table: TableData) -> str:
    """One self-contained sentence per body row, each value labelled by its column header."""
    labels = _column_labels(table)
    sentences = []
    for row in table.padded()[table.header_rows :]:
        if not any(row):
            continue
        subject, *rest = row
        pairs = [f"{labels[i + 1]}: {v}" for i, v in enumerate(rest) if v]
        lead = f"{labels[0]}: {subject}" if subject else ""
        sentences.append("; ".join(p for p in [lead, *pairs] if p) + ".")
    return "\n".join(sentences)


def render_table(table: TableData, fmt: TableFormat) -> str:
    match fmt:
        case "markdown":
            return to_markdown(table)
        case "html":
            return to_html(table)
        case "flattened":
            return to_flattened(table)
        case "row_sentences":
            return to_row_sentences(table)
