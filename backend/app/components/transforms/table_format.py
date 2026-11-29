"""Re-render every recovered table in one text format."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Transform
from app.core.builder import rebuild
from app.core.documents import ElementType, ParsedDocument
from app.core.tables import TableFormat, render_table
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class TableFormatParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: TableFormat = Field(
        "markdown",
        description=(
            "markdown keeps the grid compactly; html is explicit but costs more tokens; "
            "flattened mimics plain text extraction; row_sentences writes each row as a "
            "self-contained sentence with its column names"
        ),
        json_schema_extra={
            "x-label": "Table format",
            "x-enum-labels": {
                "markdown": "Markdown table",
                "html": "HTML table",
                "flattened": "Flattened text",
                "row_sentences": "One sentence per row",
            },
        },
    )


@register_component
class TableFormatTransform(Transform):
    meta = ComponentMeta(
        id="transform.table_format",
        stage=Stage.TRANSFORM,
        name="Table format",
        summary=(
            "Rewrites each table the parser recovered (as a grid) in the chosen text format, so "
            "you can see how the format changes chunking, retrieval and answers."
        ),
        pros=[
            "Markdown and HTML keep rows and columns explicit for the LLM",
            "Row sentences make every chunk self-explanatory, even when a table is split",
            "Free and instant: no model calls",
        ],
        cons=[
            "Only works on tables the parser recovered as a grid (not pypdf)",
            "HTML roughly doubles the tokens a table costs",
            "Row sentences no longer match quotes copied from the page word for word",
        ],
        best_for=["Table-heavy documents such as financial reports and price lists"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT (this project)",
        phase=2,
        tags=["tables"],
    )
    Params = TableFormatParams

    def transform(self, document: ParsedDocument, data: bytes) -> ParsedDocument:
        params = TableFormatParams.model_validate(self.params.model_dump())
        elements = []
        rendered = skipped = 0
        for element in document.elements:
            if element.type is ElementType.TABLE:
                if element.table is not None:
                    element = element.model_copy(
                        update={"text": render_table(element.table, params.format)}
                    )
                    rendered += 1
                else:
                    skipped += 1
            elements.append(element)
        warnings = []
        if skipped:
            warnings.append(
                f"{skipped} table(s) have no recovered grid and were left as they were."
            )
        if rendered == 0 and skipped == 0:
            warnings.append("The parser found no tables to format.")
        result = rebuild(document, elements, warnings=warnings)
        result.meta["table_format"] = {"format": params.format, "tables": rendered}
        return result
