"""Technical manual sample: safety warnings, a labelled diagram, a parts (SKU) table, a
numbered procedure, and one scanned page with no text layer.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    ListFlowable,
    ListItem,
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
    GoldItem,
    GoldSet,
    ImageFlowable,
    grid_table,
    header_footer,
    scanned_image,
    styles,
)

FILENAME = "aquapure-x200-manual.pdf"
TITLE = "AquaPure X200 Water Filtration System - Installation and Service Manual"

PARTS = [
    ("Part", "SKU", "Replace every", "Price"),
    ("Sediment pre-filter", "XF-SED-05", "6 months", "$24.90"),
    ("Carbon block filter", "XF-CB-10", "12 months", "$39.50"),
    ("Reverse osmosis membrane", "XF-RO-75", "24 months", "$89.00"),
    ("UV lamp", "XF-UV-14", "12 months", "$54.00"),
    ("O-ring and seal kit", "XF-OR-KIT", "As needed", "$12.75"),
]

STAGES = [
    "Inlet valve",
    "Sediment pre-filter",
    "Carbon block",
    "RO membrane",
    "UV chamber",
    "Outlet faucet",
]


def _diagram() -> Drawing:
    drawing = Drawing(480, 190)
    box_w, box_h, gap, y = 64, 60, 15, 90
    for i, _name in enumerate(STAGES):
        x = 10 + i * (box_w + gap)
        drawing.add(Rect(x, y, box_w, box_h, fillColor=colors.HexColor("#E3F2FD"), strokeWidth=1))
        drawing.add(String(x + box_w / 2, y + box_h / 2 - 4, str(i + 1), fontSize=14,
                           textAnchor="middle", fontName="Helvetica-Bold"))  # fmt: skip
        if i < len(STAGES) - 1:
            drawing.add(Line(x + box_w, y + box_h / 2, x + box_w + gap, y + box_h / 2))
    for i, name in enumerate(STAGES):  # legend below, like a callout key
        drawing.add(String(10 + (i % 3) * 160, 50 - (i // 3) * 16, f"{i + 1}  {name}", fontSize=8))
    drawing.add(String(10, 170, "Water flows left to right through six stages.", fontSize=8))
    return drawing


def _scan():
    lines = [
        ("7. Troubleshooting and error codes", 34, True),
        ("", 20, False),
        ("The display shows an error code when a fault is detected.", 24, False),
        ("", 16, False),
        ("E1  Filter change due - replace the filters listed in section 4.", 24, False),
        ("E2  Low inlet pressure - check that the supply valve is fully open.", 24, False),
        ("E3  UV lamp failure - replace the UV lamp (SKU XF-UV-14).", 24, False),
        ("E4  Leak detected - close the inlet valve and call service.", 24, False),
        ("", 20, False),
        ("If an error persists after the fix, unplug the unit for 60 seconds", 24, False),
        ("and restart it. Service hotline: 0800 555 0199 (fictional).", 24, False),
    ]
    return scanned_image(lines, seed=200)


def build(path: Path) -> None:
    s = styles()
    frame = Frame(MARGIN, MARGIN, PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN - 10)
    doc = BaseDocTemplate(
        str(path),
        pagesize=(PAGE_W, PAGE_H),
        title=TITLE,
        author="RAG Playground sample generator",
        invariant=1,
    )
    doc.addPageTemplates(
        [
            PageTemplate("page", [frame], onPage=header_footer(TITLE)),
            # A real scan has no text layer at all, so this page gets no running header either.
            PageTemplate("scan", [frame]),
        ]
    )
    p = lambda text, style="body": Paragraph(text, s[style])  # noqa: E731

    steps = [
        "Close the inlet valve (1) and open the outlet faucet to release pressure.",
        "Unplug the unit and wait 5 minutes for the UV lamp to cool.",
        "Unscrew the membrane housing anticlockwise using the housing wrench.",
        "Remove the old membrane and discard it with household waste.",
        "Lubricate the new membrane's O-rings with food-grade silicone grease.",
        "Insert the new XF-RO-75 membrane, seal end first, until it seats firmly.",
        "Refit the housing hand-tight, then a further quarter turn with the wrench.",
        "Open the inlet valve and flush the system for 10 minutes before drinking the water.",
    ]

    story = [
        p("AquaPure X200", "title"),
        p("Installation and Service Manual - Revision C", "subtitle"),
        Spacer(1, 16),
        p("1. Safety warnings", "h1"),
        p(
            "<b>WARNING:</b> Disconnect the power supply before opening any housing. The UV "
            "lamp emits ultraviolet light that can injure eyes and skin.",
            "warning",
        ),
        p(
            "<b>CAUTION:</b> Maximum inlet water pressure is 8.6 bar (125 psi). Fit a pressure "
            "regulator if the supply can exceed this. Operating water temperature is 4 to "
            "38 °C; do not connect to hot water.",
            "warning",
        ),
        p("2. Specifications", "h1"),
        p(
            "The X200 produces up to 280 litres of filtered water per day and needs a 230 V, "
            "50 Hz supply. It weighs 11.4 kg and fits in a standard under-sink cabinet at "
            "least 45 cm wide. Rated capacity is 3,800 litres between carbon filter changes."
        ),
        PageBreak(),
        p("3. How the system works", "h1"),
        _diagram(),
        p("Figure 1. The six treatment stages of the X200.", "caption"),
        Spacer(1, 6),
        p(
            "Water enters through the inlet valve (1), passes the sediment pre-filter (2) that "
            "traps sand and rust, and the carbon block (3) that removes chlorine and taste. "
            "The reverse osmosis membrane (4) removes dissolved salts and heavy metals, and "
            "the UV chamber (5) disinfects the water before it reaches the faucet (6)."
        ),
        PageBreak(),
        p("4. Replacement parts", "h1"),
        p(
            "Use only genuine AquaPure parts. Using other parts voids the five-year warranty "
            "on the housing and the two-year warranty on electrical components."
        ),
        Spacer(1, 6),
        grid_table(PARTS, [170, 90, 90, 70]),
        Spacer(1, 6),
        p("Table 2. Replacement parts and service intervals.", "caption"),
        PageBreak(),
        p("5. Replacing the reverse osmosis membrane", "h1"),
        p("Time required: about 30 minutes. Tools: housing wrench (supplied).", "body"),
        ListFlowable(
            [ListItem(p(step), leftIndent=14) for step in steps],
            bulletType="1",
            leftIndent=14,
        ),
        Spacer(1, 8),
        p("6. Cleaning", "h1"),
        p(
            "Wipe the exterior with a damp cloth. Do not use solvents or abrasive cleaners, "
            "which can crack the housing."
        ),
        NextPageTemplate("scan"),
        PageBreak(),
        ImageFlowable(_scan(), PAGE_W - 2 * MARGIN),
    ]
    doc.build(story)


GOLDSET = GoldSet(
    id="manual",
    title="AquaPure X200 - Installation and Service Manual",
    domain="technical",
    document=FILENAME,
    description=(
        "A fictional water filter's manual: safety warnings, a labelled flow diagram, a parts "
        "table with SKUs, a numbered procedure and a scanned troubleshooting page."
    ),
    traps=[
        "Troubleshooting page is a scanned image with no text layer",
        "Diagram labels are numbers whose meaning is in a separate legend",
        "Parts table where SKU, interval and price must stay on one row",
        "Numbered procedure whose steps can be split across chunks",
    ],
    items=[
        GoldItem(
            id="man-01",
            question="What is the maximum inlet water pressure for the X200?",
            type="factoid",
            reference_answer="8.6 bar (125 psi).",
            evidence=["Maximum inlet water pressure is 8.6 bar (125 psi)"],
            key_facts=["8.6 bar"],
            page=1,
        ),
        GoldItem(
            id="man-02",
            question="What is the SKU of the reverse osmosis membrane, and how often should it be replaced?",
            type="table",
            reference_answer="XF-RO-75, every 24 months.",
            evidence=["Reverse osmosis membrane XF-RO-75 24 months $89.00"],
            key_facts=["XF-RO-75", "24 months"],
            page=3,
        ),
        GoldItem(
            id="man-03",
            question="How long should the system be flushed after replacing the RO membrane?",
            type="factoid",
            reference_answer="10 minutes, before drinking the water.",
            evidence=["flush the system for 10 minutes before drinking the water"],
            key_facts=["10 minutes"],
            page=4,
        ),
        GoldItem(
            id="man-04",
            question="What does error code E2 mean?",
            type="factoid",
            reference_answer="Low inlet pressure: check that the supply valve is fully open.",
            evidence=["E2 Low inlet pressure - check that the supply valve is fully open"],
            key_facts=["Low inlet pressure"],
            page=5,
            trap="The troubleshooting page is a scan; a text-layer parser reads nothing from it.",
        ),
        GoldItem(
            id="man-05",
            question="The display shows E3. Which part do I need, and what does it cost?",
            type="multi_hop",
            reference_answer="E3 means UV lamp failure: replace the UV lamp, SKU XF-UV-14, $54.00.",
            evidence=[
                "E3 UV lamp failure - replace the UV lamp (SKU XF-UV-14)",
                "UV lamp XF-UV-14 12 months $54.00",
            ],
            key_facts=["XF-UV-14", "$54.00"],
            page=5,
            trap="Half of the answer is on the scanned page.",
        ),
        GoldItem(
            id="man-06",
            question="Which component removes chlorine from the water?",
            type="factoid",
            reference_answer="The carbon block (stage 3).",
            evidence=["the carbon block (3) that removes chlorine and taste"],
            key_facts=["carbon block"],
            page=2,
        ),
        GoldItem(
            id="man-07",
            question="Does the X200 support Wi-Fi or app control?",
            type="unanswerable",
            reference_answer="The manual does not mention Wi-Fi or app control.",
        ),
        GoldItem(
            id="man-08",
            question="What maintenance does the X200 need over two years?",
            type="global",
            reference_answer=(
                "Replace the sediment pre-filter every 6 months (4 times), the carbon block and "
                "UV lamp every 12 months (twice each), and the RO membrane once at 24 months, "
                "plus O-rings as needed and regular exterior cleaning."
            ),
        ),
    ],
)
