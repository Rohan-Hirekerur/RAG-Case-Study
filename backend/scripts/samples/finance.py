"""Finance sample: a fictional company's annual report full of parsing traps.

Traps: a two-column layout, a segment table with merged header cells and blank cells whose
text is stored out of reading order, a chart whose numbers exist only as loose labels, footnotes, and a repeated
running header and footer.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
)

from scripts.samples.common import (
    MARGIN,
    PAGE_H,
    PAGE_W,
    OutOfOrderTable,
    GoldItem,
    GoldSet,
    HeaderCell,
    header_footer,
    styles,
)

FILENAME = "halcyon-annual-report-2025.pdf"
TITLE = "Halcyon Ridge Industries plc - Annual Report FY2025"

SEGMENTS = [
    # name, revenue FY2025, revenue FY2024, margin FY2025, margin FY2024
    ("Industrial Automation", "498.3", "471.0", "15.2%", "14.6%"),
    # Sub-rows have no margin. Blank cells draw nothing, so the margin columns hold fewer
    # values than there are rows: realigning them by position shifts every later segment.
    ("   of which: Robotics", "212.4", "188.9", "", ""),
    ("Cloud Services", "412.6", "371.9¹", "18.4%", "15.1%"),
    ("Energy Systems", "236.9", "214.5", "9.7%", "10.3%"),
    ("Consumer Devices", "136.8", "119.0", "6.1%", "5.4%"),
    ("Total", "1,284.6", "1,176.4", "14.2%", "13.0%"),
]
# Chosen so that no Cloud Services value lands next to its label in the text layer.
TABLE_SEED = 11
QUARTERS = [("Q1", 298.4), ("Q2", 316.7), ("Q3", 331.2), ("Q4", 338.3)]


def _chart() -> Drawing:
    drawing = Drawing(230, 170)
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 30, 30, 185, 110
    chart.data = [[value for _, value in QUARTERS]]
    chart.categoryAxis.categoryNames = [q for q, _ in QUARTERS]
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = 400
    chart.valueAxis.valueStep = 100
    chart.bars[0].fillColor = colors.HexColor("#3F6E9A")
    chart.barLabels.fontSize = 7
    chart.barLabelFormat = "%.1f"
    chart.barLabels.nudge = 7
    drawing.add(chart)
    drawing.add(String(30, 155, "Quarterly revenue FY2025 ($M)", fontSize=8))
    return drawing


def _segment_table() -> OutOfOrderTable:
    headers = [
        HeaderCell("Segment", col=0, row=0, rowspan=2),
        HeaderCell("Revenue ($M)", col=1, row=0, colspan=2),
        HeaderCell("FY2025", col=1, row=1),
        HeaderCell("FY2024", col=2, row=1),
        HeaderCell("Operating margin", col=3, row=0, colspan=2),
        HeaderCell("FY2025", col=3, row=1),
        HeaderCell("FY2024", col=4, row=1),
    ]
    return OutOfOrderTable(headers, 2, SEGMENTS, [150, 82, 82, 82, 82], seed=TABLE_SEED)


def build(path: Path) -> None:
    s = styles()
    frame_w = PAGE_W - 2 * MARGIN
    col_gap = 18
    col_w = (frame_w - col_gap) / 2
    frame_h = PAGE_H - 2 * MARGIN - 10
    decorate = header_footer(TITLE)
    doc = BaseDocTemplate(
        str(path),
        pagesize=(PAGE_W, PAGE_H),
        title=TITLE,
        author="RAG Playground sample generator",
        invariant=1,
    )
    doc.addPageTemplates(
        [
            PageTemplate("full", [Frame(MARGIN, MARGIN, frame_w, frame_h)], onPage=decorate),
            PageTemplate(
                "two_col",
                [
                    Frame(MARGIN, MARGIN, col_w, frame_h, id="left"),
                    Frame(MARGIN + col_w + col_gap, MARGIN, col_w, frame_h, id="right"),
                ],
                onPage=decorate,
            ),
        ]
    )
    p = lambda text, style="body": Paragraph(text, s[style])  # noqa: E731

    story = [
        Spacer(1, 60),
        p("Halcyon Ridge Industries plc", "title"),
        p("Annual Report and Accounts for the year ended 31 December 2025", "subtitle"),
        Spacer(1, 30),
        p("Highlights of the year", "h1"),
        p(
            "Total revenue for FY2025 was $1,284.6 million, up 9.2% from $1,176.4 million in "
            "FY2024. Group operating margin improved to 14.2% from 13.0%, and net profit rose "
            "to $121.7 million, or $1.42 per share."
        ),
        p(
            "The Board recommends a full-year dividend of $0.84 per share, up from $0.76. "
            "Research and development spending reached $96.3 million, 7.5% of revenue."
        ),
        p(
            "We ended the year with 6,420 employees in 14 countries, after opening our new "
            "automation plant in Tarragona, Spain, in March 2025."
        ),
        NextPageTemplate("two_col"),
        PageBreak(),
        p("Chair's statement", "h1"),
        p(
            "2025 was a year of focus. We completed the sale of the Edge Hosting unit in "
            "January 2025 for $58 million, allowing Cloud Services to concentrate on managed "
            "industrial data platforms. Our strategy remains to grow where software and "
            "hardware meet: automation, energy and the data services that connect them."
        ),
        p(
            "The Board met eleven times during the year. I would like to thank our employees, "
            "customers and shareholders for their continued trust. - Henrik Vasquez-Moll, Chair"
        ),
        p("Chief Executive's review", "h1"),
        p(
            "Our Chief Executive Officer, Mara Okonkwo-Lind, joined Halcyon Ridge in 2021 and "
            "has led the shift towards recurring revenue. Recurring contracts now make up 38% "
            "of group revenue, compared with 31% two years ago."
        ),
        p(
            "Demand for factory automation remained strong in Europe, while consumer markets "
            "were softer in the first half. Supply-chain costs eased from the second quarter, "
            "supporting margins across most segments."
        ),
        p(
            "Europe generated 46% of revenue, North America 31%, Asia-Pacific 17% and the "
            "rest of the world 6%. We expect Asia-Pacific to be the fastest-growing region in "
            "FY2026 as the Singapore service hub opens."
        ),
        p(
            "Safety performance improved: the lost-time injury rate fell to 0.21 per 200,000 "
            "hours worked, the lowest in the company's history."
        ),
        p("Strategy and capital allocation", "h2"),
        p(
            "We will invest roughly 6% of revenue in capital expenditure each year, return "
            "around 50% of net profit as dividends, and keep net debt below 1.5 times EBITDA. "
            "Bolt-on acquisitions in industrial software remain a priority."
        ),
        NextPageTemplate("full"),
        PageBreak(),
        p("Segment performance", "h1"),
        p(
            "The table below shows revenue and operating margin by segment. Cloud Services "
            "revenue grew 10.9% as enterprise customers moved plant data to our managed "
            "platform, while Energy Systems margins were held back by fixed-price contracts "
            "signed in 2023."
        ),
        Spacer(1, 8),
        KeepTogether([_segment_table()]),
        Spacer(1, 6),
        p("Table 3. Revenue and operating margin by segment, FY2025 and FY2024.", "caption"),
        Spacer(1, 10),
        p(
            "Industrial Automation remained our largest business. Consumer Devices returned "
            "to growth after two years of decline, helped by the new Halo thermostat range."
        ),
        Spacer(1, 120),
        p(
            "¹ FY2024 Cloud Services revenue has been restated to exclude the divested Edge "
            "Hosting unit, which contributed $44.2 million of revenue in FY2024.",
            "small",
        ),
        NextPageTemplate("two_col"),
        PageBreak(),
        p("Quarterly trading", "h1"),
        _chart(),
        p("Figure 4. Revenue by quarter, FY2025.", "caption"),
        p(
            "Revenue built steadily through the year as new automation orders were delivered. "
            "The fourth quarter was the strongest, helped by year-end energy-storage "
            "installations in Germany and the Netherlands."
        ),
        p("Risks and uncertainties", "h1"),
        p(
            "Our principal risks are a slowdown in industrial capital spending, component "
            "shortages, cyber-security incidents affecting customer platforms, and currency "
            "movements, as most costs are in euros while we report in US dollars."
        ),
        p(
            "Climate-related risks include physical risk to two coastal facilities and "
            "transition risk in Energy Systems; both are reviewed by the Audit Committee."
        ),
        p("Outlook for FY2026", "h1"),
        p(
            "For FY2026 we expect revenue of between $1.36 billion and $1.40 billion and a "
            "group operating margin of around 15%. Guidance assumes stable exchange rates and "
            "no further acquisitions."
        ),
        p(
            "We will publish our first-half results on 28 July 2026 and hold a capital markets "
            "day in Tarragona in October 2026."
        ),
    ]
    doc.build(story)


GOLDSET = GoldSet(
    id="finance",
    title="Halcyon Ridge Industries - Annual Report FY2025",
    domain="finance",
    document=FILENAME,
    description=(
        "A fictional industrial company's annual report: highlights, a two-column review, a "
        "segment table, a revenue chart, risks and guidance."
    ),
    traps=[
        "Segment table with merged and blank cells whose text is stored out of reading order",
        "Two-column narrative pages",
        "Chart values exist only as floating labels",
        "Footnote that changes how a table value should be read",
        "Repeated running header and footer on every page",
        "Group-level margin on page 1 that is easy to confuse with a segment margin",
    ],
    items=[
        GoldItem(
            id="fin-01",
            question="What was Halcyon Ridge's total revenue in FY2025?",
            type="factoid",
            reference_answer="$1,284.6 million, up 9.2% from $1,176.4 million in FY2024.",
            evidence=["Total revenue for FY2025 was $1,284.6 million, up 9.2%"],
            key_facts=["1,284.6"],
            page=1,
        ),
        GoldItem(
            id="fin-02",
            question="What was the operating margin of the Cloud Services segment in FY2025?",
            type="table",
            reference_answer="18.4% (up from 15.1% in FY2024).",
            evidence=["Cloud Services 412.6 371.9 18.4% 15.1%"],
            key_facts=["18.4%"],
            page=3,
            trap=(
                "The table looks normal, but its cells are stored out of reading order, so a "
                "text-layer parser returns a jumble in which 18.4% is nowhere near 'Cloud "
                "Services'. The group margin of 14.2% on page 1 is a tempting wrong answer."
            ),
        ),
        GoldItem(
            id="fin-03",
            question="Which segment had the highest revenue in FY2025, and how much was it?",
            type="table",
            reference_answer="Industrial Automation, with $498.3 million.",
            evidence=["Industrial Automation 498.3 471.0 15.2% 14.6%"],
            key_facts=["Industrial Automation", "498.3"],
            page=3,
            trap="Out-of-order table text loses which revenue belongs to which segment.",
        ),
        GoldItem(
            id="fin-04",
            question=(
                "By how much did Cloud Services revenue grow from FY2024 to FY2025, and why "
                "was the FY2024 figure restated?"
            ),
            type="multi_hop",
            reference_answer=(
                "It grew by $40.7 million (10.9%), from $371.9 million to $412.6 million. "
                "FY2024 was restated to exclude the divested Edge Hosting unit."
            ),
            evidence=[
                "Cloud Services 412.6 371.9 18.4% 15.1%",
                "FY2024 Cloud Services revenue has been restated to exclude the divested Edge "
                "Hosting unit",
            ],
            key_facts=["10.9%", "Edge Hosting"],
            page=3,
            trap="Needs the table row and a footnote that end up in different chunks.",
        ),
        GoldItem(
            id="fin-05",
            question="Who is the Chief Executive Officer of Halcyon Ridge?",
            type="factoid",
            reference_answer="Mara Okonkwo-Lind, who joined in 2021.",
            evidence=[
                "Our Chief Executive Officer, Mara Okonkwo-Lind, joined Halcyon Ridge in 2021"
            ],
            key_facts=["Mara Okonkwo-Lind"],
            page=2,
        ),
        GoldItem(
            id="fin-06",
            question="What revenue guidance did the company give for FY2026?",
            type="factoid",
            reference_answer="Between $1.36 billion and $1.40 billion, with a margin of about 15%.",
            evidence=["For FY2026 we expect revenue of between $1.36 billion and $1.40 billion"],
            key_facts=["1.36", "1.40"],
            page=4,
        ),
        GoldItem(
            id="fin-07",
            question="What was revenue in the third quarter of FY2025?",
            type="table",
            reference_answer="$331.2 million.",
            evidence=["Q3 331.2"],
            key_facts=["331.2"],
            page=4,
            trap="The value exists only as a bar label in a chart.",
        ),
        GoldItem(
            id="fin-08",
            question="What share of revenue came from Asia-Pacific?",
            type="factoid",
            reference_answer="17%.",
            evidence=["Asia-Pacific 17%"],
            key_facts=["17%"],
            page=2,
        ),
        GoldItem(
            id="fin-09",
            question="What was Halcyon Ridge's revenue in FY2019?",
            type="unanswerable",
            reference_answer="The report does not say; it covers FY2025 and FY2024 only.",
        ),
        GoldItem(
            id="fin-10",
            question="What are the main themes of this annual report?",
            type="global",
            reference_answer=(
                "Steady growth (revenue up 9.2%) with improving margins, a sharper focus after "
                "selling Edge Hosting, a shift to recurring revenue, expansion in Tarragona and "
                "Asia-Pacific, and guidance for further growth in FY2026."
            ),
        ),
    ],
)
